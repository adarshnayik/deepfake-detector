from flask import Flask, render_template, request, jsonify, send_from_directory
import os
import json
import time
import math
import requests
from datetime import datetime
import base64
import io
from pathlib import Path
import tempfile
from urllib.parse import urlparse

# Try to import dependencies with granular fallbacks
HAS_TF = False
HAS_CV2 = False
HAS_PIL = False
HAS_TORCH = False
torch_model = None
torch_preprocess = None

# NumPy (required for array operations)
try:
    import numpy as np
except Exception:
    print("NumPy not available - this is required for the application to work")
    raise

# TensorFlow (optional for model inference)
try:
    from tensorflow.keras.models import load_model
    from tensorflow.keras.preprocessing import image
    HAS_TF = True
except Exception:
    print("TensorFlow not available - running without model inference")

# OpenCV (used for image analysis)
try:
    import cv2
    HAS_CV2 = True
except Exception:
    print("OpenCV (cv2) not available - image analysis will use fallbacks")

# PIL (used for image I/O and stats)
try:
    from PIL import Image, ImageStat, ImageEnhance
    HAS_PIL = True
except Exception:
    print("PIL not available - some features will use fallbacks")

app = Flask(__name__, static_folder='../static', template_folder='../templates')
project_upload_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'uploads'))
default_upload_dir = tempfile.gettempdir() if os.environ.get('VERCEL') else project_upload_dir
app.config['UPLOAD_FOLDER'] = os.environ.get('UPLOAD_FOLDER', default_upload_dir)
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024  # 10MB max file size

# Ensure uploads directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Performance figures are read from an evaluation artifact, never hard-coded.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def latest_completed_model_path():
    """Find the newest checkpoint whose training run completed evaluation."""
    training_root = PROJECT_ROOT / 'training_runs'
    completed_runs = []
    for run_dir in training_root.glob('deepfake_*'):
        checkpoint_path = run_dir / 'best_model.pt'
        final_metrics_path = run_dir / 'final_metrics.json'
        if not checkpoint_path.is_file() or not final_metrics_path.is_file():
            continue

        try:
            with final_metrics_path.open(encoding='utf-8') as metrics_file:
                final_metrics = json.load(metrics_file)
        except (OSError, ValueError) as exc:
            print(f"Could not read training results at {final_metrics_path}: {exc}")
            continue

        if final_metrics.get('model_file') == checkpoint_path.name:
            completed_runs.append((final_metrics_path.stat().st_mtime, checkpoint_path))

    if completed_runs:
        return str(max(completed_runs, key=lambda run: run[0])[1])
    return str(training_root / 'deepfake_20261015_191421' / 'best_model.pt')


model_path = os.environ.get('DEEPFAKE_MODEL_PATH') or latest_completed_model_path()
inference_api_url = os.environ.get('DEEPFAKE_INFERENCE_API_URL', '').rstrip('/')
inference_api_token = os.environ.get('DEEPFAKE_INFERENCE_API_TOKEN', '')
parsed_inference_api_url = urlparse(inference_api_url)
inference_api_url_is_secure = (
    parsed_inference_api_url.scheme == 'https'
    or (
        parsed_inference_api_url.scheme == 'http'
        and parsed_inference_api_url.hostname in {'localhost', '127.0.0.1', '::1'}
    )
)
remote_inference_configured = bool(
    inference_api_url and inference_api_token and inference_api_url_is_secure
)
if inference_api_url and not remote_inference_configured:
    print("Remote inference requires a token and HTTPS (HTTP is allowed only for localhost)")

default_report_path = Path(model_path).parent / 'final_metrics.json'
if not default_report_path.is_file():
    default_report_path = PROJECT_ROOT / 'training' / 'experiment_report.json'
report_path = os.environ.get('DEEPFAKE_EVALUATION_REPORT', str(default_report_path))
env_flag = os.environ.get('DEEPFAKE_ENABLE_EXPERIMENTAL_MODEL')
if env_flag is None:
    experimental_inference_enabled = os.path.isfile(model_path) or remote_inference_configured
else:
    experimental_inference_enabled = env_flag == '1'

model_metrics = {
    'accuracy': None,
    'precision': None,
    'recall': None,
    'f1_score': None,
    'version': 'Not loaded',
    'model_status': 'unavailable',
    'evaluation_scope': 'No trained model loaded',
    'gallery_spot_check_accuracy': None,
    'gallery_spot_check_count': None,
    'experimental_inference_enabled': experimental_inference_enabled,
}

if os.path.isfile(report_path):
    try:
        with open(report_path, encoding='utf-8') as report_file:
            report = json.load(report_file)
        measured = report.get('held_out_test', {})
        gallery_check = report.get('project_gallery_spot_check', {})
        model_metrics.update({
            'accuracy': round(measured.get('accuracy', 0) * 100, 2),
            'precision': round(measured.get('fake_precision', 0) * 100, 2),
            'recall': round(measured.get('fake_recall', 0) * 100, 2),
            'f1_score': round(measured.get('fake_f1', 0) * 100, 2),
            'metric_scope': 'Fake class (label 0)',
            'evaluation_scope': (
                f"{measured['count']:,} held-out dataset test images; "
                "camera/domain accuracy has not been validated"
                if measured.get('count') is not None
                else model_metrics['evaluation_scope']
            ),
            'gallery_spot_check_accuracy': (
                round(gallery_check['accuracy'] * 100, 2)
                if gallery_check.get('accuracy') is not None
                else None
            ),
            'gallery_spot_check_count': gallery_check.get('count'),
        })
    except (OSError, ValueError, TypeError) as exc:
        print(f"Could not read model evaluation report: {exc}")

# Analysis history is process-local; no fake historical records are inserted.
analysis_history = []
model = None
tensorflow_model_path = os.environ.get(
    'TENSORFLOW_MODEL_PATH', str(PROJECT_ROOT / 'deepfake_detector_model.keras')
)
if HAS_TF and os.path.isfile(tensorflow_model_path):
    try:
        model = load_model(tensorflow_model_path)
        model_metrics.update({'version': 'TensorFlow model', 'model_status': 'loaded_tensorflow'})
        print(f"TensorFlow model loaded from {tensorflow_model_path}")
    except Exception as exc:
        print(f"Could not load TensorFlow model: {exc}")

try:
    import torch
    from torch import nn
    from torchvision import models, transforms
    HAS_TORCH = True
except Exception as exc:
    print(f"PyTorch inference unavailable: {exc}")

if HAS_TORCH and experimental_inference_enabled and os.path.isfile(model_path):
    try:
        checkpoint = torch.load(model_path, map_location='cpu', weights_only=True)
        torch_model = models.efficientnet_b0(weights=None)
        torch_model.classifier[1] = nn.Linear(torch_model.classifier[1].in_features, 2)
        torch_model.load_state_dict(checkpoint['state_dict'])
        torch_model.eval()
        normalization = checkpoint.get('normalization', {})
        image_size = int(checkpoint.get('image_size', 224))
        torch_preprocess = transforms.Compose([
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=normalization.get('mean', (0.485, 0.456, 0.406)),
                std=normalization.get('std', (0.229, 0.224, 0.225)),
            ),
        ])
        model_metrics.update({
            'version': 'Experimental EfficientNet-B0',
            'model_status': 'loaded_experimental',
        })
        print(f"Experimental PyTorch model loaded from {model_path}")
    except Exception as exc:
        torch_model = None
        torch_preprocess = None
        print(f"Could not load experimental PyTorch model: {exc}")
elif HAS_TORCH and os.path.isfile(model_path):
    model_metrics.update({
        'model_status': 'experimental_disabled',
        'version': 'Experimental EfficientNet-B0 (disabled)',
    })
elif remote_inference_configured and experimental_inference_enabled:
    model_metrics.update({
        'version': 'Remote Experimental EfficientNet-B0',
        'model_status': 'remote_configured',
    })
elif inference_api_url and not remote_inference_configured:
    model_metrics.update({
        'version': 'Remote inference misconfigured',
        'model_status': 'remote_misconfigured',
    })

if (
    (not os.path.isfile(model_path) and not remote_inference_configured)
    or not experimental_inference_enabled
):
    model_metrics.update({
        'accuracy': None,
        'precision': None,
        'recall': None,
        'f1_score': None,
        'metric_scope': 'Evaluation report exists locally, but no enabled model is loaded on this deployment',
    })

@app.route('/', methods=['GET', 'POST'])
def upload_file():
    """Handle file upload and prediction requests."""
    if request.method == 'POST':
        if (
            model is None
            and torch_model is None
            and not (remote_inference_configured and experimental_inference_enabled)
        ):
            return render_template(
                'index.html',
                error='No trained model is available on this deployment. Image predictions are disabled rather than randomized.',
                **model_metrics
            ), 503
        if 'file' not in request.files:
            return render_template('index.html', error='No file part in the request', **model_metrics)
        
        file = request.files['file']
        if file.filename == '':
            return render_template('index.html', error='No file selected', **model_metrics)
        
        if file and allowed_file(file.filename):
            try:
                # Save uploaded file with secure filename
                import werkzeug.utils
                secure_filename = werkzeug.utils.secure_filename(file.filename)
                upload_dir = app.config['UPLOAD_FOLDER']
                os.makedirs(upload_dir, exist_ok=True)
                filename = os.path.join(upload_dir, secure_filename)
                file.save(filename)
                
                # Perform comprehensive analysis
                start_time = time.time()
                analysis_results = comprehensive_analysis(filename)
                processing_time = round(time.time() - start_time, 3)
                analysis_results['processing_time'] = processing_time
                
                # Add the already-computed model prediction to process-local history.
                prediction = 1.0 if analysis_results['prediction'] == 'Fake' else 0.0
                prediction_percentage = analysis_results['prediction_percentage']
                is_edited, editing_percentage = detect_image_editing(filename)
                add_to_history({
                    'id': f"analysis_{int(time.time())}",
                    'timestamp': datetime.now().isoformat(),
                    'filename': secure_filename,
                    'prediction': 'Fake' if prediction > 0.5 else 'Real',
                    'confidence': prediction_percentage,
                    'is_edited': is_edited,
                    'editing_confidence': editing_percentage,
                    'scores': analysis_results
                })
                
                # Clean up
                os.remove(filename)
                
                return render_template('index.html', **analysis_results, **model_metrics)
            except Exception as e:
                # Clean up file if it exists
                try:
                    if 'filename' in locals() and os.path.exists(filename):
                        os.remove(filename)
                except:
                    pass
                return render_template(
                    'index.html',
                    error=f'Image analysis failed: {str(e)}',
                    **model_metrics
                ), 503 if model is None and torch_model is None else 400
        else:
            return render_template('index.html', error='Allowed file types are PNG, JPG, JPEG', **model_metrics)
    
    return render_template('index.html', **model_metrics)

@app.route('/api/analysis_history')
def get_analysis_history():
    """API endpoint to get analysis history."""
    return jsonify(analysis_history[-10:])  # Last 10 analyses

@app.route('/api/model_stats')
def get_model_stats():
    """API endpoint to get model statistics."""
    return jsonify({
        **model_metrics,
        'analyses_this_process': len(analysis_history),
        'real_predictions_this_process': sum(item['prediction'] == 'Real' for item in analysis_history),
        'fake_predictions_this_process': sum(item['prediction'] == 'Fake' for item in analysis_history),
    })

@app.route('/api/start_training', methods=['POST'])
def start_training():
    """Training is an offline workflow; do not simulate training in the web app."""
    return jsonify({
        'status': 'unavailable',
        'message': 'Real training runs offline using training/train_deepfake.py. This web endpoint does not simulate training.',
        'model_available': torch_model is not None or model is not None,
    }), 501

@app.route('/api/training_status', methods=['GET'])
def get_training_status():
    """Report the latest offline training progress from local training runs."""
    training_root = PROJECT_ROOT / 'training_runs'
    if not training_root.exists():
        return jsonify({
            'status': 'offline_only',
            'message': 'Training is not running in this web process. Use the offline training script.',
            'model_available': torch_model is not None or model is not None,
        })

    status_files = sorted(
        training_root.glob('**/training_status.json'),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not status_files:
        return jsonify({
            'status': 'offline_only',
            'message': 'No active offline training status file was found yet.',
            'model_available': torch_model is not None or model is not None,
        })

    status_path = status_files[0]
    try:
        with open(status_path, 'r', encoding='utf-8') as status_file:
            payload = json.load(status_file)
    except (OSError, ValueError, TypeError):
        return jsonify({
            'status': 'offline_only',
            'message': 'Training status file exists but could not be read.',
            'model_available': torch_model is not None or model is not None,
        })

    progress = float(payload.get('progress_percent', 0.0))
    accuracy = payload.get('accuracy')
    loss = payload.get('loss')
    return jsonify({
        'status': payload.get('status', 'offline_only'),
        'message': payload.get('note', 'Training is running offline.'),
        'current_epoch': int(payload.get('epoch', 0)),
        'total_epochs': int(payload.get('epochs_total', 0)),
        'progress': progress,
        'accuracy': accuracy,
        'loss': loss,
        'model_available': torch_model is not None or model is not None,
    })

@app.route('/api/stop_training', methods=['POST'])
def stop_training():
    """There is no in-process training job to stop."""
    return jsonify({'status': 'offline_only', 'message': 'No web training job is running.'}), 409

@app.route('/api/download_model', methods=['GET'])
def download_model():
    """Serve the local checkpoint whenever it exists, even if the app is not actively loaded into memory."""
    try:
        if not os.path.isfile(model_path):
            return jsonify({
                'status': 'unavailable',
                'message': 'No local checkpoint was found for download. The experimental model is stored locally and is not included in GitHub.',
            }), 404
        return send_from_directory(os.path.dirname(model_path), os.path.basename(model_path), as_attachment=True)
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

# Additional page routes
@app.route('/training')
def training():
    """Training dashboard page."""
    return render_template('training.html')

@app.route('/statistics')
def statistics():
    """Statistics and analytics page."""
    return render_template('statistics.html')

@app.route('/about')
def about():
    """About page."""
    return render_template('about.html')

@app.route('/contact')
def contact():
    """Contact page."""
    return render_template('contact.html')

@app.route('/realtime')
def realtime():
    """Real-time detection page."""
    return render_template('realtime.html')

def allowed_file(filename):
    """Check if file has allowed extension."""
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def predict_image(file_path):
    """Return fake probability and predicted-class confidence percentage."""
    try:
        if model and HAS_TF:
            # Use actual model prediction
            img = image.load_img(file_path, target_size=(128, 128))
            img_array = image.img_to_array(img)
            img_array = np.expand_dims(img_array, axis=0)
            # Normalize to [0,1] if model expects it
            try:
                img_array = img_array / 255.0
                result = model.predict(img_array, verbose=0)
                prediction = float(result[0][0])
            except Exception:
                # Fallback in case model input pipeline differs
                result = model.predict(np.expand_dims(image.img_to_array(image.load_img(file_path, target_size=(128, 128))), axis=0), verbose=0)
                prediction = float(result[0][0])
            fake_probability = prediction
            prediction_percentage = max(fake_probability, 1 - fake_probability) * 100
        elif torch_model is not None and torch_preprocess is not None:
            if not HAS_PIL:
                raise RuntimeError('Pillow is required for PyTorch inference')
            with Image.open(file_path) as source_image:
                input_tensor = torch_preprocess(source_image.convert('RGB')).unsqueeze(0)
            with torch.inference_mode():
                probabilities = torch_model(input_tensor).softmax(dim=1)[0]
            fake_probability = float(probabilities[0].item())
            prediction_percentage = max(fake_probability, 1 - fake_probability) * 100
        elif remote_inference_configured and experimental_inference_enabled:
            headers = {'Authorization': f'Bearer {inference_api_token}'}
            try:
                with open(file_path, 'rb') as image_file:
                    response = requests.post(
                        f'{inference_api_url}/predict',
                        headers=headers,
                        files={'file': (Path(file_path).name, image_file)},
                        timeout=(5, 45),
                    )
                response.raise_for_status()
            except requests.HTTPError as exc:
                raise RuntimeError(
                    f"Remote inference API returned HTTP {response.status_code}"
                ) from exc
            except requests.RequestException as exc:
                raise RuntimeError("Could not reach the remote inference API") from exc

            try:
                fake_probability = float(response.json()['fake_probability'])
            except (KeyError, TypeError, ValueError) as exc:
                raise RuntimeError("Remote inference API returned an invalid response") from exc
            if not math.isfinite(fake_probability) or not 0 <= fake_probability <= 1:
                raise RuntimeError("Remote inference API returned an invalid fake probability")
            prediction_percentage = max(fake_probability, 1 - fake_probability) * 100
        else:
            raise RuntimeError('No trained inference model is loaded')

        return fake_probability, prediction_percentage
    except Exception as e:
        print(f"Error in predict_image: {e}")
        raise

def analyze_image_features(file_path):
    """Analyze various image features for detailed reporting."""
    if HAS_CV2 and HAS_PIL:
        try:
            # Load image with OpenCV and PIL
            img_cv = cv2.imread(file_path)
            img_pil = Image.open(file_path)
            if img_cv is None:
                raise ValueError("Failed to read image with OpenCV")

            # Edge detection analysis
            gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
            edges = cv2.Canny(gray, 50, 150)
            edge_density = (np.sum(edges > 0) / edges.size) * 100
            edge_score = min(100, max(0, edge_density * 10))

            # Color analysis
            stat = ImageStat.Stat(img_pil)
            color_variance = float(np.var(stat.mean))
            color_score = min(100, max(0, color_variance * 2))

            # Texture analysis using Laplacian variance
            laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            texture_score = min(100, max(0, laplacian_var / 10))

            # Geometric features based on contour analysis
            contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            geometric_score = min(100, max(0, len(contours) / 10))

            # Noise analysis
            noise_level = calculate_noise_level(gray)

            # Compression artifacts detection
            compression_score = detect_compression_artifacts(img_cv)

            return {
                'edge_score': round(edge_score, 1),
                'color_score': round(color_score, 1),
                'texture_score': round(texture_score, 1),
                'geometric_score': round(geometric_score, 1),
                'noise_level': round(noise_level, 1),
                'compression_score': round(compression_score, 1)
            }
        except Exception as e:
            print(f"Error in image analysis: {e}")
            return {
                'edge_score': None,
                'color_score': None,
                'texture_score': None,
                'geometric_score': None,
                'noise_level': None,
                'compression_score': None
            }

    # These handcrafted feature metrics require OpenCV and are unavailable here.
    return {
        'edge_score': None,
        'color_score': None,
        'texture_score': None,
        'geometric_score': None,
        'noise_level': None,
        'compression_score': None
    }

def calculate_noise_level(gray_image):
    """Calculate noise level in the image."""
    if not HAS_CV2:
        return None
    # Use standard deviation of Laplacian as noise measure
    laplacian = cv2.Laplacian(gray_image, cv2.CV_64F)
    noise = float(laplacian.std())
    return min(100, max(0, noise / 50 * 100))

def detect_compression_artifacts(img):
    """Detect JPEG compression artifacts."""
    if not HAS_CV2:
        return None
    # Convert to YUV color space
    yuv = cv2.cvtColor(img, cv2.COLOR_BGR2YUV)
    y_channel = yuv[:, :, 0]
    
    # Calculate DCT to detect 8x8 block artifacts
    h, w = y_channel.shape
    block_size = 8
    artifact_score = 0.0
    
    for i in range(0, h - block_size, block_size):
        for j in range(0, w - block_size, block_size):
            block = y_channel[i:i+block_size, j:j+block_size].astype(np.float32)
            dct = cv2.dct(block)
            # High frequency components indicate compression
            high_freq = float(np.sum(np.abs(dct[4:, 4:])))
            artifact_score += high_freq
    
    # Normalize score
    total_blocks = (h // block_size) * (w // block_size)
    if total_blocks > 0:
        artifact_score = artifact_score / total_blocks / 1000 * 100
    
    return min(100, max(0, artifact_score))

def detect_image_editing(file_path):
    """Detect if image has been edited/manipulated and return editing percentage."""
    if HAS_CV2:
        try:
            img = cv2.imread(file_path)
            if img is None:
                raise ValueError("Failed to read image with OpenCV")
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

            # Detect JPEG compression artifacts
            compression_score = detect_compression_artifacts(img)

            # Detect noise inconsistencies
            noise_score = detect_noise_inconsistencies(gray)

            # Detect edge inconsistencies
            edge_score = detect_edge_inconsistencies(gray)

            # Detect color inconsistencies
            color_score = detect_color_inconsistencies(img)

            # Combine scores for editing detection
            editing_score = (compression_score + noise_score + edge_score + color_score) / 4

            # Determine if image is edited
            is_edited = editing_score > 45
            editing_percentage = min(99, max(1, editing_score))

            return is_edited, editing_percentage
        except Exception as e:
            print(f"Error in editing detection: {e}")
            return False, None

    # Editing analysis is unavailable without OpenCV; do not simulate a result.
    return False, None

def detect_noise_inconsistencies(gray_image):
    """Detect noise inconsistencies that indicate editing."""
    if not HAS_CV2:
        return None
    # Divide image into blocks and analyze noise
    h, w = gray_image.shape
    block_size = 32
    noise_scores = []

    for i in range(0, h - block_size, block_size):
        for j in range(0, w - block_size, block_size):
            block = gray_image[i:i+block_size, j:j+block_size]
            noise = float(cv2.Laplacian(block, cv2.CV_64F).var())
            noise_scores.append(noise)

    if len(noise_scores) > 1:
        noise_variance = float(np.var(noise_scores))
        return min(100, noise_variance / 100)
    return 0

def detect_edge_inconsistencies(gray_image):
    """Detect edge inconsistencies that indicate editing."""
    if not HAS_CV2:
        return None
    edges = cv2.Canny(gray_image, 50, 150)

    # Analyze edge density in different regions
    h, w = gray_image.shape
    regions = [
        edges[:h//2, :w//2],  # Top-left
        edges[:h//2, w//2:],  # Top-right
        edges[h//2:, :w//2],  # Bottom-left
        edges[h//2:, w//2:]   # Bottom-right
    ]

    edge_densities = [(np.sum(r > 0) / r.size) for r in regions if r.size > 0]

    if len(edge_densities) > 1:
        edge_variance = float(np.var(edge_densities))
        return min(100, edge_variance * 1000)
    return 0

def detect_color_inconsistencies(img):
    """Detect color inconsistencies that indicate editing."""
    if not HAS_CV2:
        return None
    # Convert to LAB color space for better color analysis
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_channel, a_channel, b_channel = cv2.split(lab)

    # Analyze color distribution in different regions
    h, w, _ = img.shape
    regions = [
        lab[:h//2, :w//2],  # Top-left
        lab[:h//2, w//2:],  # Top-right
        lab[h//2:, :w//2],  # Bottom-left
        lab[h//2:, w//2:]   # Bottom-right
    ]

    mean_colors = [cv2.mean(region)[:3] for region in regions]

    if len(mean_colors) > 1:
        color_variance = float(np.var(mean_colors, axis=0).mean())
        return min(100, color_variance * 10)
    return 0

def comprehensive_analysis(file_path):
    """Run a comprehensive analysis of the image."""
    try:
        # 1. Predict with the deep learning model
        prediction, prediction_percentage = predict_image(file_path)
        prediction_label = "Fake" if prediction > 0.5 else "Real"

        # 2. Analyze image features
        feature_scores = analyze_image_features(file_path)

        # 3. Detect image editing
        is_edited, editing_percentage = detect_image_editing(file_path)

        # 4. Generate detailed text report
        report = generate_report(prediction_label, prediction_percentage, feature_scores, is_edited, editing_percentage)

        # 5. Create visualization
        visualization_url = create_visualization(file_path, feature_scores, prediction_label)

        # Binary classifier probabilities are separate from the editing heuristic.
        fake_percentage = round(prediction * 100, 2)
        real_percentage = round(100 - fake_percentage, 2)
        edited_percentage = round(editing_percentage, 2) if editing_percentage is not None else None
        main_prediction = prediction_label
        confidence = round(prediction_percentage, 2)

        return {
            'prediction': main_prediction,
            'prediction_percentage': round(prediction_percentage, 2),
            'confidence': round(confidence, 2),
            'real_percentage': real_percentage,
            'fake_percentage': fake_percentage,
            'edited_percentage': edited_percentage,
            'is_edited': is_edited,
            'editing_percentage': round(editing_percentage, 2),
            'report': report,
            'visualization_url': visualization_url,
            'image_filename': os.path.basename(file_path),
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            **feature_scores
        }
    except Exception as e:
        print(f"Error in comprehensive_analysis: {e}")
        raise

def add_to_history(analysis_results):
    """Add analysis results to the history."""
    analysis_history.insert(0, analysis_results)
    if len(analysis_history) > 20:  # Keep last 20
        analysis_history.pop()

def generate_report(prediction, percentage, scores, is_edited, editing_percentage):
    """Generate a detailed text report."""
    editing_report = (
        f"**Editing Analysis:** Estimated **{'edited' if is_edited else 'original'}** with {editing_percentage:.1f}% heuristic score.\n\n"
        if editing_percentage is not None
        else "**Editing Analysis:** Unavailable (OpenCV is not installed).\n\n"
    )
    report = (
        f"**Prediction:** The model is {percentage:.1f}% confident that the image is **{prediction}**.\n"
        + editing_report
        + "**Detailed Scores (0-100):**\n"
        + f"- Edge Consistency: {scores['edge_score'] if scores['edge_score'] is not None else 'Unavailable'}\n"
        + f"- Color Consistency: {scores['color_score'] if scores['color_score'] is not None else 'Unavailable'}\n"
        + f"- Texture Uniformity: {scores['texture_score'] if scores['texture_score'] is not None else 'Unavailable'}\n"
        + f"- Geometric Consistency: {scores['geometric_score'] if scores['geometric_score'] is not None else 'Unavailable'}\n"
        + f"- Noise Level: {scores['noise_level'] if scores['noise_level'] is not None else 'Unavailable'}\n"
        + f"- Compression Artifacts: {scores['compression_score'] if scores['compression_score'] is not None else 'Unavailable'}\n"
    )
    return report

def create_visualization(file_path, scores, prediction):
    """Create a visual summary of the analysis."""
    if not HAS_PIL or not HAS_CV2:
        return "/static/deepfake-detector.png"  # Fallback image

    try:
        img = Image.open(file_path).convert("RGB")
        img_cv = cv2.imread(file_path)
        if img_cv is None:
            raise ValueError("Failed to read image with OpenCV for visualization")

        # Create a visual overlay
        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        
        # Add heatmap based on edge density
        gray = cv2.cvtColor(img_cv, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 50, 150)
        heatmap = cv2.applyColorMap(edges, cv2.COLORMAP_HOT)
        heatmap_pil = Image.fromarray(cv2.cvtColor(heatmap, cv2.COLOR_BGR2RGBA))
        overlay = Image.alpha_composite(overlay, Image.blend(Image.new('RGBA', overlay.size), heatmap_pil, 0.3))

        # Add text summary
        from PIL import ImageDraw, ImageFont
        draw = ImageDraw.Draw(overlay)
        try:
            font = ImageFont.truetype("arial.ttf", 24)
        except IOError:
            font = ImageFont.load_default()

        text = f"Prediction: {prediction}\n" \
               f"Edge: {scores['edge_score']} | Color: {scores['color_score']} | Texture: {scores['texture_score']}"
        
        # Position text at the bottom
        text_position = (10, img.height - 60)
        draw.text(text_position, text, font=font, fill=(255, 255, 255, 220))

        # Combine image and overlay
        combined = Image.alpha_composite(img.convert('RGBA'), overlay)
        
        # Save to a buffer
        buf = io.BytesIO()
        combined.save(buf, format='PNG')
        buf.seek(0)
        
        # Encode as base64
        img_base64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        return f"data:image/png;base64,{img_base64}"
        
    except Exception as e:
        print(f"Error creating visualization: {e}")
        return "/static/deepfake-detector.png"  # Fallback image

# Export app for Vercel
# Vercel will automatically use the 'app' object as the WSGI application
# No need for a custom handler

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=False, host='0.0.0.0', port=port)
