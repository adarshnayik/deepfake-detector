# 🚀 How to Run the AI Deepfake Detector

## Quick Start (Simplest Method)

### Option 1: Using the Launcher Script (Recommended)
```bash
python run.py
```

If your terminal is in the parent workspace folder (the folder containing
`project 1`), the workspace-level launcher also supports the same command:
```powershell
python run.py
```
Install the project's dependencies first if needed:
```powershell
python -m pip install -r "project 1\requirements.txt"
```

### Option 2: Direct Run
```bash
python api/index.py
```

## 📋 Prerequisites

- **Python**: 3.8 or higher (You have Python 3.13.5 ✅)
- **Dependencies**: Already installed ✅
  - Flask 3.1.1
  - TensorFlow 2.20.0
  - OpenCV 4.12.0
  - NumPy, Pillow, etc.

## 🎯 Step-by-Step Guide

### 1. Open Terminal
Navigate to the project directory:
```bash
cd C:\Projects\deepfake-detector
```

### 2. Run the Application
Choose one of these commands:

**Method A - Using launcher:**
```bash
python run.py
```

**Method B - Direct run:**
```bash
python api/index.py
```

**Method C - Using Python module:**
```bash
python -m flask --app api.index run
```

### 3. Access the Application
Once the server starts, open your browser and go to:
```
http://localhost:5000
```

### 4. Stop the Server
Press `Ctrl+C` in the terminal to stop the server.

## 🌐 Available Pages

Once running, you can access:

- **Home (Detection)**: http://localhost:5000/
- **Training**: http://localhost:5000/training
- **Statistics**: http://localhost:5000/statistics
- **Real-time Detection**: http://localhost:5000/realtime
- **About**: http://localhost:5000/about
- **Contact**: http://localhost:5000/contact

## 🔍 Troubleshooting

### Issue: Port Already in Use
If port 5000 is busy, the app will automatically try other ports. Check the terminal output for the actual port.

Or manually specify a different port:
```bash
$env:PORT=8080; python api/index.py
```

### Issue: Import Errors
If you see import errors, install dependencies:
```bash
pip install -r requirements.txt
```

### Issue: Model Not Found
Image prediction is disabled when no trained model is available. The experimental PyTorch checkpoint is local-only, opt-in, and not production validated. Training runs offline with `training/train_deepfake.py`; the browser training page does not create a model.

### Issue: Camera Not Working (Real-time Page)
- Ensure your browser has camera permissions
- Use HTTPS or localhost (required by modern browsers)
- Check if another application is using the camera

## 📊 Features Available

### ✅ Currently Working:
- Image upload and analysis
- Model predictions only when a compatible checkpoint is installed and enabled
- All page navigation
- Contact form
- Statistics dashboard
- Training interface

### 🔄 Requires Training:
- Actual ML predictions are unavailable unless a compatible model is installed
- Real-time camera detection with trained model
- Gallery detection accuracy (requires trained model)

## 🎓 Training a Model

Training runs offline; the web training page does not start a training job. The
gallery candidate uses only a small, selected set of gallery portraits and is
experimental, not independently validated. To continue its original three
epochs to eight, run this from the project folder in PowerShell:

```powershell
& "..\.venv\Scripts\python.exe" training\train_gallery_candidate.py `
  --checkpoint training_runs\gallery_candidate_20261026_152737\gallery_candidate.pt `
  --epochs 5 --epochs-completed 3
```

The script creates a new timestamped candidate under `training_runs`; it does
not replace the active model. To run that candidate locally, set
`DEEPFAKE_MODEL_PATH` to its `gallery_candidate.pt` path and
`DEEPFAKE_ENABLE_EXPERIMENTAL_MODEL=1` before starting `python run.py`.

## 🔧 Environment Variables

Optional environment variables:
```bash
PORT=5000                    # Server port (default: 5000)
UPLOAD_FOLDER=/tmp/uploads   # Upload directory
MAX_CONTENT_LENGTH=10MB      # Max file size
```

## 💡 Tips

1. **First Run**: Static pages load; uploads require an installed trained model
2. **Production**: For deployment, use Vercel or Railway (configs included)
3. **Development**: Flask debug mode is disabled by default for security
4. **Performance**: First prediction may be slow due to model loading

### Experimental PyTorch checkpoint (opt-in)

Install `training/requirements.txt` in the local environment. The app automatically selects the newest completed local run containing both `best_model.pt` and `final_metrics.json`; set `DEEPFAKE_MODEL_PATH` to override it. Training runs are not loaded until they finish, and a server restart is required to load a newly completed checkpoint. The experimental model reached 94.36% on its held-out dataset split but only 53.7% on the 41-image project gallery spot-check, so it has poor transfer to the project's own images and should not be used for production decisions. A high benchmark score does not guarantee correct predictions for photos from a particular camera. Checkpoints are not committed or deployed to Vercel.

## 📞 Support

- **Project Team**: Adarsh, Anil, and Kiran
- **Email**: adarshnayik2@gmail.com
- **Phone**: +91 9900893665
- **GitHub**: [@adarshnayik](https://github.com/adarshnayik)

---

**Made with ❤️ by Adarsh, Anil, and Kiran**
