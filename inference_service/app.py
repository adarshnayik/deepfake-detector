from __future__ import annotations

import hmac
import os
import pickle
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any

import torch
from flask import Flask, jsonify, request
from PIL import Image, UnidentifiedImageError
from torch import nn
from torchvision import models, transforms


MODEL_PATH = Path(os.environ.get('MODEL_PATH', '/data/best_model.pt'))
INFERENCE_API_TOKEN = os.environ.get('INFERENCE_API_TOKEN', '')
MODEL_UPLOAD_TOKEN = os.environ.get('MODEL_UPLOAD_TOKEN', '')
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_MODEL_BYTES = 50 * 1024 * 1024
if not INFERENCE_API_TOKEN:
    raise RuntimeError('INFERENCE_API_TOKEN must be configured')

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = MAX_MODEL_BYTES


def load_model(checkpoint_path: Path) -> tuple[nn.Module, Any]:
    checkpoint = torch.load(checkpoint_path, map_location='cpu', weights_only=True)
    if not isinstance(checkpoint, dict) or not isinstance(checkpoint.get('state_dict'), dict):
        raise ValueError('Checkpoint must contain a state_dict')

    model = models.efficientnet_b0(weights=None)
    model.classifier[1] = nn.Linear(model.classifier[1].in_features, 2)
    model.load_state_dict(checkpoint['state_dict'])
    model.eval()

    normalization = checkpoint.get('normalization', {})
    if not isinstance(normalization, dict):
        raise ValueError('Checkpoint normalization must be a mapping')
    image_size = int(checkpoint.get('image_size', 224))
    if image_size < 1:
        raise ValueError('Checkpoint image_size must be positive')
    preprocessing = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=normalization.get('mean', (0.485, 0.456, 0.406)),
            std=normalization.get('std', (0.229, 0.224, 0.225)),
        ),
    ])
    return model, preprocessing


_model: nn.Module | None = None
_preprocessing: Any = None
_model_lock = Lock()

if MODEL_PATH.is_file():
    _model, _preprocessing = load_model(MODEL_PATH)
else:
    app.logger.warning("No model checkpoint found yet; provision it using /admin/model")


def authorized(expected_token: str) -> bool:
    scheme, separator, supplied_token = request.headers.get('Authorization', '').partition(' ')
    return (
        bool(expected_token)
        and bool(separator)
        and scheme.lower() == 'bearer'
        and hmac.compare_digest(supplied_token, expected_token)
    )


@app.get('/health')
def health() -> Any:
    return jsonify({
        'status': 'ready' if _model is not None else 'awaiting_model',
        'model_loaded': _model is not None,
    })


@app.errorhandler(413)
def request_too_large(_error: Exception) -> tuple[Any, int]:
    return jsonify({'error': 'Request is too large'}), 413


@app.post('/predict')
def predict() -> tuple[Any, int] | Any:
    if not authorized(INFERENCE_API_TOKEN):
        return jsonify({'error': 'Unauthorized'}), 401
    if request.content_length and request.content_length > MAX_IMAGE_BYTES + 64 * 1024:
        return jsonify({'error': 'Image exceeds the 10 MB limit'}), 413

    upload = request.files.get('file')
    if upload is None or not upload.filename:
        return jsonify({'error': 'An image file is required'}), 400
    if Path(upload.filename).suffix.lower() not in {'.jpg', '.jpeg', '.png'}:
        return jsonify({'error': 'Only JPG and PNG images are supported'}), 400

    with _model_lock:
        model = _model
        preprocessing = _preprocessing
    if model is None or preprocessing is None:
        return jsonify({'error': 'Model checkpoint has not been provisioned'}), 503

    try:
        with Image.open(upload.stream) as source_image:
            source_image.load()
            input_tensor = preprocessing(source_image.convert('RGB')).unsqueeze(0)
    except (Image.DecompressionBombError, OSError, UnidentifiedImageError):
        return jsonify({'error': 'Uploaded file is not a valid supported image'}), 400

    with torch.inference_mode():
        probabilities = model(input_tensor).softmax(dim=1)[0]
    fake_probability = float(probabilities[0].item())
    prediction = 'Fake' if fake_probability >= 0.5 else 'Real'
    return jsonify({
        'prediction': prediction,
        'fake_probability': fake_probability,
        'confidence': max(fake_probability, 1 - fake_probability) * 100,
    })


@app.post('/admin/model')
def upload_model() -> tuple[Any, int]:
    global _model, _preprocessing

    if not MODEL_UPLOAD_TOKEN:
        return jsonify({'error': 'Not found'}), 404
    if not authorized(MODEL_UPLOAD_TOKEN):
        return jsonify({'error': 'Unauthorized'}), 401

    upload = request.files.get('model')
    if upload is None or not upload.filename:
        return jsonify({'error': 'A model checkpoint is required'}), 400
    if request.content_length and request.content_length > MAX_MODEL_BYTES:
        return jsonify({'error': 'Checkpoint exceeds the 50 MB limit'}), 413

    temporary_path: Path | None = None
    try:
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=MODEL_PATH.parent, suffix='.pt', delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
        upload.save(temporary_path)
        candidate_model, candidate_preprocessing = load_model(temporary_path)
        os.replace(temporary_path, MODEL_PATH)
        with _model_lock:
            _model = candidate_model
            _preprocessing = candidate_preprocessing
    except (EOFError, KeyError, pickle.UnpicklingError, RuntimeError, TypeError, ValueError) as exc:
        app.logger.warning("Rejected invalid model checkpoint: %s", exc)
        return jsonify({'error': 'Invalid model checkpoint'}), 400
    except OSError as exc:
        app.logger.error("Could not store model checkpoint: %s", exc)
        return jsonify({'error': 'Could not store model checkpoint'}), 500
    finally:
        if temporary_path is not None and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError as exc:
                app.logger.warning("Could not remove temporary checkpoint file: %s", exc)

    return jsonify({'status': 'loaded'}), 200
