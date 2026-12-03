Live Model - https://deepfake-detector-ai.vercel.app/
# 🧠 AI Deepfake Detection Platform

[![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://python.org)
[![Flask](https://img.shields.io/badge/Flask-3.x-green.svg)](https://flask.palletsprojects.com)
[![TensorFlow](https://img.shields.io/badge/TensorFlow-2.x-orange.svg)](https://tensorflow.org)
[![Vercel](https://img.shields.io/badge/Deployed%20on-Vercel-black.svg)](https://vercel.com)

> **Experimental face-image research demo with offline training and measured held-out evaluation. The current model is not production validated.**

![Deepfake Detector](deepfake-detector.png)

---

## 🌟 Key Features

> **Model status (experimental):** The local app selects the newest completed EfficientNet-B0 training run automatically; set `DEEPFAKE_MODEL_PATH` to override it. Dataset test accuracy does not establish accuracy on photos from a specific device or camera. The checkpoint scored 94.36% on its 21,316-image held-out test split, but only 22/41 (53.7%) on the project's gallery spot-check, so it is not production validated. Checkpoints and training datasets are not committed. Vercel can use the separate PyTorch inference API described in [DEPLOYMENT.md](DEPLOYMENT.md), once that service and its secrets are configured.

### 🎯 **Core Detection**
- **Experimental Model**: The latest completed offline-trained EfficientNet-B0 checkpoint, when available
- **Local Image Inference**: Experimental predictions from the selected local checkpoint
- **Batch Processing**: Not currently implemented
- **Advanced Metrics**: Precision, recall, F1-score, and accuracy tracking

### 🚀 **Training System**
- **Offline Training Script**: Runs locally and uses train/validation/test splits
- **Evaluation Report**: Separate held-out test results; web UI does not simulate training
- **Model Checkpointing**: Experimental checkpoint saved locally and ignored by Git
- **Training Logs**: Kept in local, ignored run directories

### 📊 **Analytics & Visualization**
- **Statistics**: Held-out evaluation results and current-process prediction counts
- **Interactive Charts**: Beautiful Chart.js visualizations
- **Training Report**: Saved experimental held-out evaluation metrics
- **Model Comparison**: Not available until comparable evaluated models exist
- **Detection Gallery**: Browse example images (labels are not an independent benchmark)

### 🎨 **Modern UI/UX**
- **Responsive Design**: Mobile-first, works on all devices
- **Dark/Light Themes**: Customizable interface themes
- **Drag & Drop Upload**: Intuitive file upload experience
- **Live Progress**: No web-simulated training progress; real training runs offline
- **Professional Dashboard**: Clean, modern interface design

---

## 🚀 Quick Start

### Prerequisites
- Python 3.8 or higher
- pip package manager
- 4GB+ RAM recommended
- Modern web browser

### Installation

1. **Clone the repository**
```bash
git clone https://github.com/adarshnayik/deepfake-detector.git
cd deepfake-detector
```

2. **Install dependencies**
```bash
pip install -r requirements.txt
```

3. **Run the application**
```bash
python run.py
```

The application will start at `http://localhost:5000`

**Alternative run methods:**
```bash
# Using Flask directly
python api/index.py

# Using Flask CLI
flask --app api.index run
```

---

## 📱 Usage Guide

### 1. **Image Detection**
- Navigate to the home page
- Drag & drop an image or click to browse
- Select detection model (if multiple available)
- View instant results with confidence scores
- See detailed analysis metrics

### 2. **Model Training**
- Go to the Training page
- Configure training parameters:
  - Number of epochs
  - Batch size
  - Learning rate
  - Model architecture
- Start training and monitor:
    - Offline training and held-out evaluation report (web dashboard does not simulate training)
  - Epoch progress bars
  - Training logs
  - Validation metrics
- Download trained model when complete

### 3. **Analytics Dashboard**
- View comprehensive statistics
- Analyze detection history
- Compare model performances
- Monitor system health
- Export analytics data

### 4. **Gallery**
- Browse detection examples
- Filter by categories
- View detailed analysis results
- Learn from real cases

---

## 🏗️ Project Structure

```
deepfake-detector/
├── api/
│   └── index.py              # Main Flask application
├── templates/
│   ├── index.html            # Home/Detection page
│   ├── training.html         # Training interface
│   ├── statistics.html       # Analytics dashboard
│   ├── about.html            # About page
│   └── contact.html          # Contact page
├── static/
│   ├── training-manager.js   # Training logic
│   ├── chatbot.js            # AI assistant
│   ├── theme-manager.js      # Theme switching
│   └── gallery/              # Detection examples
├── models/                   # Trained model files
├── datasets/                 # Training datasets
├── checkpoints/              # Model checkpoints
├── logs/                     # Training logs
├── requirements.txt          # Python dependencies
├── vercel.json              # Vercel deployment config
└── run.py                   # Application launcher
```

---

## 🔧 API Endpoints

### Detection
```bash
POST /api/upload              # Upload and analyze image
GET  /api/models              # Get available models
GET  /api/statistics          # Get system statistics
```

### Training
```bash
POST /api/train/start         # Start model training
GET  /api/train/status        # Get training status
GET  /api/train/logs          # Get training logs
POST /api/train/stop          # Stop training
```

### Utilities
```bash
POST /api/chatbot             # AI assistant chat
GET  /api/health              # System health check
```

---

## 🚀 Deployment

### Vercel (Recommended)

**Quick Deploy:**
1. Push code to GitHub
2. Import repository on [vercel.com](https://vercel.com)
3. Click "Deploy"

**CLI Deploy:**
```bash
# Install Vercel CLI
npm i -g vercel

# Login and deploy
vercel login
vercel --prod
```

📖 **Detailed Guide**: See [DEPLOYMENT.md](DEPLOYMENT.md)

### Local Production
```bash
# Using Gunicorn
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 api.index:app

# Using Waitress (Windows)
pip install waitress
waitress-serve --port=5000 api.index:app
```

---

## 📊 Model Architecture

### Default CNN Model
```
Input (224x224x3)
    ↓
Conv2D (32 filters) → ReLU → MaxPool
    ↓
Conv2D (64 filters) → ReLU → MaxPool
    ↓
Conv2D (128 filters) → ReLU → MaxPool
    ↓
Flatten → Dense (128) → Dropout (0.5)
    ↓
Output (2 classes: Real/Fake)
```

### Training Features
- **Optimizer**: Adam with configurable learning rate
- **Loss Function**: Binary crossentropy
- **Metrics**: Accuracy, precision, recall, F1-score
- **Callbacks**: ModelCheckpoint, EarlyStopping, ReduceLROnPlateau
- **Data Augmentation**: Rotation, flip, zoom, shift

---

## 📈 Performance Metrics

| Metric | Value |
|--------|-------|
| **Held-out test accuracy** | 94.36% (one experimental epoch) |
| **Fake-class precision** | 94.43% |
| **Fake-class recall** | 94.33% |
| **Fake-class F1** | 94.38% |
| **Project gallery spot-check** | 53.7% (22/41; not an independent benchmark) |

*The test set contains 21,316 identity-isolated examples and was not used for training/model selection. Poor gallery transfer means this model is not production validated. See `training/experiment_report.json`.*

---

## 🛠️ Development

### Setup Development Environment
```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run in debug mode
python run.py
```

### Running Tests
```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=api tests/
```

---

## 📚 Documentation

- **[DEPLOYMENT.md](DEPLOYMENT.md)** - Deployment guide for Vercel/Railway
- **[DEPLOYMENT_STATUS.md](DEPLOYMENT_STATUS.md)** - Current deployment status
- **[GITHUB_PUSH_RESOLUTION.md](GITHUB_PUSH_RESOLUTION.md)** - Git optimization guide
- **[HOW_TO_RUN.md](HOW_TO_RUN.md)** - Detailed running instructions

---

## 🤝 Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 👨‍💻 Project Team

- Adarsh
- Anil
- Kiran

- **Email**: adarshnayik2@gmail.com
- **Phone**: +91 9900893665
- **GitHub**: [@adarshnayik](https://github.com/adarshnayik)

---

## 🙏 Acknowledgments

- **TensorFlow** - Deep learning framework
- **Flask** - Web framework
- **Bootstrap** - UI framework
- **Chart.js** - Data visualization
- **Vercel** - Deployment platform
- All contributors and researchers in deepfake detection

## Experimental local model inference

The trained checkpoint is stored locally in the ignored `training_runs/` directory and is not uploaded to GitHub. Install the packages from `training/requirements.txt`, then set `DEEPFAKE_ENABLE_EXPERIMENTAL_MODEL=1` and `DEEPFAKE_MODEL_PATH` to the checkpoint path before starting Flask. For Vercel, configure the separate PyTorch inference API as described in [DEPLOYMENT.md](DEPLOYMENT.md); without that service, hosted predictions remain unavailable rather than randomized. The model remains experimental because its in-project gallery spot-check was only 53.7%.

The contact form posts to FormSubmit at `adarshnayik2@gmail.com`; the mailbox owner must complete the service's first-use confirmation before submissions can be delivered. No email credentials are stored in this repository.

---

## 📊 Repository Stats

![Repository Size](https://img.shields.io/github/repo-size/adarshnayik/deepfake-detector)
![Last Commit](https://img.shields.io/github/last-commit/adarshnayik/deepfake-detector)
![Issues](https://img.shields.io/github/issues/adarshnayik/deepfake-detector)
![Pull Requests](https://img.shields.io/github/issues-pr/adarshnayik/deepfake-detector)

---

## 🔮 Roadmap

- [ ] Video deepfake detection
- [ ] Real-time webcam analysis
- [ ] Multi-language support
- [ ] Mobile app (React Native)
- [ ] API rate limiting and authentication
- [ ] Advanced model architectures (EfficientNet, Vision Transformer)
- [ ] Explainable AI visualizations
- [ ] Batch API for enterprise use

---

## ⚠️ Disclaimer

This tool is for educational and research purposes. While it provides deepfake detection capabilities, no system is 100% accurate. Always verify critical information through multiple sources.

---

<div align="center">

**⭐ Star this repository if you found it helpful!**

Made with ❤️ by Adarsh, Anil, and Kiran

[Report Bug](https://github.com/adarshnayik/deepfake-detector/issues) · [Request Feature](https://github.com/adarshnayik/deepfake-detector/issues) · [Documentation](https://github.com/adarshnayik/deepfake-detector/wiki)

</div>
