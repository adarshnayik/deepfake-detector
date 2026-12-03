"""Fine-tune an experimental candidate using selected portrait files in the gallery.

The candidate is saved separately and is not selected automatically by the app.
This small gallery subset has no independent test set, so its training metrics
must not be interpreted as evidence of generalization.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms


IMAGE_SIZE = 224
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
LABEL_NAMES = {0: "fake", 1: "real"}
REAL_FILES = (
    "authentic_person_1.jpg",
    "authentic_person_3.jpg",
    "authentic_person_4.jpg",
    "authentic_person_5.jpg",
)


class GalleryPortraitDataset(Dataset[tuple[torch.Tensor, int]]):
    def __init__(self, examples: list[tuple[Path, int]], training: bool) -> None:
        self.examples = examples
        operations: list[Any] = [transforms.Resize((IMAGE_SIZE, IMAGE_SIZE))]
        if training:
            operations.append(transforms.RandomHorizontalFlip(p=0.5))
        operations.extend(
            [
                transforms.ToTensor(),
                transforms.Normalize(mean=MEAN, std=STD),
            ]
        )
        self.transform = transforms.Compose(operations)

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        path, label = self.examples[index]
        with Image.open(path) as image:
            return self.transform(image.convert("RGB")), label


def collect_examples(gallery_root: Path) -> list[tuple[Path, int]]:
    examples = [
        (gallery_root / "fake" / path.name, 0)
        for path in sorted((gallery_root / "fake").glob("fake_person_*.jpg"))
    ]
    examples.extend(
        (gallery_root / "fake" / path.name, 0)
        for path in sorted((gallery_root / "fake").glob("deepfake_sample_*.jpg"))
    )
    examples.extend((gallery_root / "real" / filename, 1) for filename in REAL_FILES)

    missing = [str(path) for path, _ in examples if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Selected gallery images are missing: {missing}")
    counts = Counter(label for _, label in examples)
    if counts[0] == 0 or counts[1] == 0:
        raise RuntimeError(f"Gallery needs both fake and real portraits; found {dict(counts)}")
    return examples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    project_root = Path(__file__).resolve().parents[1]
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=project_root
        / "training_runs"
        / "deepfake_20261015_191421"
        / "best_model.pt",
    )
    parser.add_argument(
        "--gallery-root",
        type=Path,
        default=project_root / "static" / "gallery",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=project_root / "training_runs",
    )
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--epochs-completed", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    args = parser.parse_args()
    if (
        args.epochs < 1
        or args.epochs_completed < 0
        or args.batch_size < 1
        or args.learning_rate <= 0
    ):
        parser.error(
            "epochs and batch-size must be positive; epochs-completed cannot be negative; "
            "learning-rate must be positive"
        )
    if not args.checkpoint.is_file():
        raise FileNotFoundError(f"Initialization checkpoint not found: {args.checkpoint}")

    previous_metrics: list[dict[str, Any]] = []
    if args.epochs_completed:
        previous_report_path = args.checkpoint.parent / "gallery_candidate_report.json"
        if not previous_report_path.is_file():
            raise FileNotFoundError(
                f"Cannot resume without the previous report: {previous_report_path}"
            )
        previous_report = json.loads(previous_report_path.read_text(encoding="utf-8"))
        previous_metrics = previous_report.get("training_metrics_only", [])
        if len(previous_metrics) != args.epochs_completed:
            raise RuntimeError(
                f"Checkpoint report has {len(previous_metrics)} completed epochs, "
                f"not {args.epochs_completed}"
            )

    random.seed(42)
    torch.manual_seed(42)
    torch.set_num_threads(max(1, min(8, torch.get_num_threads())))
    examples = collect_examples(args.gallery_root)
    counts = Counter(label for _, label in examples)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    dataset = GalleryPortraitDataset(examples, training=True)
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=True)
    evaluation_loader = DataLoader(
        GalleryPortraitDataset(examples, training=False),
        batch_size=args.batch_size,
        shuffle=False,
    )

    checkpoint = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
    model = models.efficientnet_b0(weights=None)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
    model.load_state_dict(checkpoint["state_dict"])
    model.to(device)

    class_weights = torch.tensor(
        [len(examples) / (2 * counts[label]) for label in (0, 1)],
        dtype=torch.float32,
        device=device,
    )
    loss_fn = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)

    args.output_root.mkdir(parents=True, exist_ok=True)
    run_dir = args.output_root / datetime.now().strftime("gallery_candidate_%Y%m%d_%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=False)
    training_metrics: list[dict[str, Any]] = list(previous_metrics)

    print(
        f"Fine-tuning {len(examples)} gallery portraits ({counts[0]} fake, {counts[1]} real)"
        f" for {args.epochs} additional epochs on {device}; output: {run_dir}",
        flush=True,
    )
    for epoch in range(args.epochs_completed + 1, args.epochs_completed + args.epochs + 1):
        model.train()
        for images, labels in loader:
            images = images.to(device)
            labels = labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = loss_fn(logits, labels)
            loss.backward()
            optimizer.step()

        model.eval()
        total_loss = 0.0
        correct = 0
        seen = 0
        with torch.inference_mode():
            for images, labels in evaluation_loader:
                images = images.to(device)
                labels = labels.to(device)
                logits = model(images)
                loss = loss_fn(logits, labels)
                batch_size = int(labels.shape[0])
                total_loss += float(loss.item()) * batch_size
                correct += int((logits.argmax(dim=1) == labels).sum().item())
                seen += batch_size
        metrics = {
            "epoch": epoch,
            "training_loss": total_loss / max(seen, 1),
            "training_accuracy": correct / max(seen, 1),
        }
        training_metrics.append(metrics)
        print(json.dumps(metrics), flush=True)

    model.cpu().eval()
    model_file = "gallery_candidate.pt"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "architecture": "efficientnet_b0",
            "image_size": IMAGE_SIZE,
            "label_mapping": LABEL_NAMES,
            "normalization": {"mean": MEAN, "std": STD},
            "fine_tuned_from": str(args.checkpoint.resolve()),
            "gallery_finetuning_epochs": args.epochs_completed + args.epochs,
            "training_data": "selected portraits from the project's static/gallery folders",
        },
        run_dir / model_file,
    )
    report = {
        "status": "experimental_not_independently_validated",
        "model_file": model_file,
        "fine_tuned_from": str(args.checkpoint.resolve()),
        "source": "selected portraits from static/gallery",
        "label_mapping": LABEL_NAMES,
        "image_count": len(examples),
        "class_counts": {"fake": counts[0], "real": counts[1]},
        "included_files": [
            {"file": path.relative_to(args.gallery_root).as_posix(), "label": LABEL_NAMES[label]}
            for path, label in examples
        ],
        "excluded_note": (
            "Non-portrait images, label cards, and illustrated samples were excluded. "
            "Gallery folder labels were used as supplied."
        ),
        "evaluation_note": (
            "No independent validation or test split is possible with this small gallery. "
            "Training metrics do not measure generalization."
        ),
        "epochs": args.epochs_completed + args.epochs,
        "epochs_this_run": args.epochs,
        "batch_size": args.batch_size,
        "learning_rate": args.learning_rate,
        "training_metrics_only": training_metrics,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (run_dir / "gallery_candidate_report.json").write_text(
        json.dumps(report, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"CANDIDATE {run_dir / model_file}", flush=True)


if __name__ == "__main__":
    main()
