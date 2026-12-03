"""Train an isolated face deepfake classifier from the public HF benchmark.

This script never reads or writes the application's existing model files. It
creates a fresh timestamped run directory and preserves the dataset-provided
train/validation/test splits.
"""

from __future__ import annotations

import argparse
import json
import os
import random
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
from datasets import load_dataset
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms
from tqdm import tqdm


DATASET_ID = "ThinothW/Deepfake-Identity-Isolated-Dataset-PreP"
LABEL_NAMES = {0: "fake", 1: "real"}
IMAGE_SIZE = 224
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)


class FaceImageDataset(Dataset[tuple[torch.Tensor, int]]):
    """Adapt a Hugging Face image split to the PyTorch Dataset interface."""

    def __init__(self, split: Any, training: bool) -> None:
        self.split = split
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
        return len(self.split)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        row = self.split[index]
        image = row["image"]
        if not isinstance(image, Image.Image):
            raise TypeError(f"Expected decoded PIL image, got {type(image).__name__}")
        return self.transform(image.convert("RGB")), int(row["label"])


def classification_metrics(confusion: torch.Tensor) -> dict[str, float | int]:
    """Return accuracy and class-aware metrics; class 0 is fake, class 1 real."""
    matrix = confusion.to(dtype=torch.float64)
    total = int(matrix.sum().item())
    fake_recall = float(matrix[0, 0] / matrix[0].sum().clamp(min=1))
    real_recall = float(matrix[1, 1] / matrix[1].sum().clamp(min=1))
    fake_precision = float(matrix[0, 0] / matrix[:, 0].sum().clamp(min=1))
    fake_f1 = (
        2 * fake_precision * fake_recall / (fake_precision + fake_recall)
        if fake_precision + fake_recall
        else 0.0
    )
    return {
        "count": total,
        "accuracy": float(matrix.diag().sum() / max(total, 1)),
        "balanced_accuracy": (fake_recall + real_recall) / 2,
        "fake_precision": fake_precision,
        "fake_recall": fake_recall,
        "fake_f1": fake_f1,
        "real_recall": real_recall,
    }


def run_epoch(
    model: nn.Module,
    loader: DataLoader,
    loss_fn: nn.Module,
    device: torch.device,
    optimizer: torch.optim.Optimizer | None,
    description: str,
) -> dict[str, Any]:
    training = optimizer is not None
    model.train(training)
    total_loss = 0.0
    total_count = 0
    confusion = torch.zeros((2, 2), dtype=torch.int64)

    progress = tqdm(loader, desc=description, unit="batch", leave=False)
    with torch.set_grad_enabled(training):
        for images, labels in progress:
            images = images.to(device, non_blocking=device.type == "cuda")
            labels = labels.to(device, non_blocking=device.type == "cuda")
            if training:
                optimizer.zero_grad(set_to_none=True)

            logits = model(images)
            loss = loss_fn(logits, labels)
            if training:
                loss.backward()
                optimizer.step()

            batch_size = int(labels.shape[0])
            total_loss += float(loss.detach().item()) * batch_size
            total_count += batch_size
            predictions = logits.detach().argmax(dim=1)
            encoded = labels.detach() * 2 + predictions
            confusion += torch.bincount(encoded.cpu(), minlength=4).reshape(2, 2)
            progress.set_postfix(loss=f"{total_loss / max(total_count, 1):.4f}")

    metrics = classification_metrics(confusion)
    metrics["loss"] = total_loss / max(total_count, 1)
    metrics["confusion_matrix"] = confusion.tolist()
    return metrics


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_training_status(
    path: Path,
    status: str,
    epoch: int,
    total_epochs: int,
    accuracy: float | None = None,
    loss: float | None = None,
    note: str = "",
) -> None:
    payload = {
        "status": status,
        "epoch": int(epoch),
        "epochs_total": int(total_epochs),
        "progress_percent": round((epoch / max(total_epochs, 1)) * 100, 2),
        "accuracy": accuracy,
        "loss": loss,
        "note": note,
    }
    write_json(path, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "training_runs",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
        / "datasets",
    )
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.workers < 0:
        parser.error("epochs and batch-size must be positive; workers cannot be negative")

    seed = 42
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.set_num_threads(max(1, min(8, os.cpu_count() or 1)))

    run_name = datetime.now().strftime("deepfake_%Y%m%d_%H%M%S")
    run_dir = args.output_root / run_name
    run_dir.mkdir(parents=True, exist_ok=False)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "metrics.jsonl"

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}; output: {run_dir.resolve()}", flush=True)
    print(f"Loading {DATASET_ID}; cache: {args.cache_dir.resolve()}", flush=True)
    dataset = load_dataset(DATASET_ID, cache_dir=str(args.cache_dir))
    required_splits = {"train", "validation", "test"}
    if not required_splits.issubset(dataset.keys()):
        raise RuntimeError(f"Dataset missing required splits: {required_splits - set(dataset.keys())}")

    split_counts: dict[str, dict[str, int]] = {}
    for split_name in sorted(required_splits):
        labels = Counter(int(value) for value in dataset[split_name]["label"])
        if set(labels) != {0, 1}:
            raise RuntimeError(f"Unexpected labels in {split_name}: {dict(labels)}")
        split_counts[split_name] = {LABEL_NAMES[key]: labels[key] for key in sorted(labels)}
        print(f"{split_name}: {split_counts[split_name]}", flush=True)

    write_json(
        run_dir / "run_config.json",
        {
            "dataset": DATASET_ID,
            "label_mapping": LABEL_NAMES,
            "image_size": IMAGE_SIZE,
            "architecture": "EfficientNet-B0 (ImageNet initialization)",
            "epochs_requested": args.epochs,
            "batch_size": args.batch_size,
            "learning_rate": args.learning_rate,
            "seed": seed,
            "device": str(device),
            "split_counts": split_counts,
            "license_note": "Research-use dataset; verify source dataset terms and cite the dataset and its sources.",
        },
    )

    train_data = FaceImageDataset(dataset["train"], training=True)
    validation_data = FaceImageDataset(dataset["validation"], training=False)
    test_data = FaceImageDataset(dataset["test"], training=False)
    train_loader = DataLoader(
        train_data,
        batch_size=args.batch_size,
        shuffle=True,
        num_workers=args.workers,
        pin_memory=device.type == "cuda",
    )
    validation_loader = DataLoader(
        validation_data,
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.workers,
        pin_memory=device.type == "cuda",
    )
    test_loader = DataLoader(
        test_data,
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.workers,
        pin_memory=device.type == "cuda",
    )

    weights = models.EfficientNet_B0_Weights.DEFAULT
    model = models.efficientnet_b0(weights=weights)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
    model.to(device)
    loss_fn = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW(
        (parameter for parameter in model.parameters() if parameter.requires_grad),
        lr=args.learning_rate,
        weight_decay=1e-4,
    )

    best_validation_accuracy = -1.0
    best_checkpoint = run_dir / "best_model.pt"
    status_path = run_dir / "training_status.json"
    write_training_status(
        status_path,
        "running",
        0,
        args.epochs,
        note=f"Preparing dataset and model for {args.epochs} epochs",
    )
    for epoch in range(1, args.epochs + 1):
        train_metrics = run_epoch(
            model, train_loader, loss_fn, device, optimizer, f"train {epoch}/{args.epochs}"
        )
        validation_metrics = run_epoch(
            model, validation_loader, loss_fn, device, None, f"validation {epoch}/{args.epochs}"
        )
        record = {
            "epoch": epoch,
            "train": train_metrics,
            "validation": validation_metrics,
        }
        with log_path.open("a", encoding="utf-8") as log_file:
            log_file.write(json.dumps(record) + "\n")
        print(json.dumps(record), flush=True)

        write_training_status(
            status_path,
            "running",
            epoch,
            args.epochs,
            accuracy=float(validation_metrics["accuracy"]),
            loss=float(validation_metrics["loss"]),
            note=f"Epoch {epoch}/{args.epochs} complete",
        )

        if validation_metrics["accuracy"] > best_validation_accuracy:
            best_validation_accuracy = float(validation_metrics["accuracy"])
            temporary_checkpoint = run_dir / "best_model.pt.tmp"
            torch.save(
                {
                    "state_dict": model.state_dict(),
                    "architecture": "efficientnet_b0",
                    "image_size": IMAGE_SIZE,
                    "label_mapping": LABEL_NAMES,
                    "normalization": {"mean": MEAN, "std": STD},
                    "dataset": DATASET_ID,
                    "validation_metrics": validation_metrics,
                },
                temporary_checkpoint,
            )
            temporary_checkpoint.replace(best_checkpoint)

    checkpoint = torch.load(best_checkpoint, map_location=device, weights_only=False)
    model.load_state_dict(checkpoint["state_dict"])
    test_metrics = run_epoch(model, test_loader, loss_fn, device, None, "held-out test")
    final_results = {
        "dataset": DATASET_ID,
        "held_out_test": test_metrics,
        "best_validation": checkpoint["validation_metrics"],
        "model_file": best_checkpoint.name,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "test_set_used_for_training_or_selection": False,
    }
    write_json(run_dir / "final_metrics.json", final_results)
    write_training_status(
        status_path,
        "completed",
        args.epochs,
        args.epochs,
        accuracy=float(test_metrics["accuracy"]),
        loss=float(test_metrics["loss"]),
        note=f"Training complete; held-out test accuracy {test_metrics['accuracy']:.4f}",
    )
    print("FINAL_RESULTS " + json.dumps(final_results), flush=True)


if __name__ == "__main__":
    main()