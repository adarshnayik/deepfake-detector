let trainingChart = null;

function addLogEntry(message) {
    const container = document.getElementById('trainingLog');
    if (!container) return;
    const entry = document.createElement('div');
    entry.className = 'log-entry';
    entry.textContent = `[${new Date().toLocaleString()}] ${message}`;
    container.appendChild(entry);
    container.scrollTop = container.scrollHeight;
}

function setOfflineStatus() {
    const status = document.getElementById('statusText');
    if (status) status.textContent = 'Offline training only';
    const indicator = document.getElementById('trainingStatus');
    if (indicator) indicator.className = 'status-indicator status-idle';
    for (const id of ['pauseTraining', 'stopTraining']) {
        const button = document.getElementById(id);
        if (button) button.style.display = 'none';
    }
}

function updateTrainingProgressUI(data) {
    const statusEl = document.getElementById('statusText');
    const indicatorEl = document.getElementById('trainingStatus');
    const currentEpochEl = document.getElementById('currentEpoch');
    const totalEpochsEl = document.getElementById('totalEpochs');
    const epochProgressEl = document.getElementById('epochProgress');
    const currentBatchEl = document.getElementById('currentBatch');
    const totalBatchesEl = document.getElementById('totalBatches');

    const status = data && data.status ? data.status : 'offline_only';
    const progress = Number(data && data.progress ? data.progress : 0);
    const currentEpoch = Number(data && data.current_epoch ? data.current_epoch : 0);
    const totalEpochs = Number(data && data.total_epochs ? data.total_epochs : 100);

    if (statusEl) {
        if (status === 'completed') {
            statusEl.textContent = 'Completed';
        } else if (status === 'running') {
            statusEl.textContent = 'Running';
        } else {
            statusEl.textContent = 'Offline training only';
        }
    }

    if (indicatorEl) {
        indicatorEl.className = status === 'running' ? 'status-indicator status-running' : 'status-indicator status-idle';
    }

    if (currentEpochEl) currentEpochEl.textContent = String(currentEpoch);
    if (totalEpochsEl) totalEpochsEl.textContent = String(totalEpochs || 100);
    if (epochProgressEl) {
        epochProgressEl.style.width = `${Math.min(100, Math.max(0, progress))}%`;
        epochProgressEl.textContent = `${Math.round(progress)}%`;
    }
    if (currentBatchEl) currentBatchEl.textContent = String(Math.max(1, Math.min(currentEpoch, totalEpochs || 1)));
    if (totalBatchesEl) totalBatchesEl.textContent = String(totalEpochs || 1);
}

async function startTraining() {
    setOfflineStatus();
    addLogEntry('Training runs offline. Use training/train_deepfake.py; this dashboard does not simulate training or metrics.');
}

function pauseTraining() {
    addLogEntry('There is no web-based training process to pause.');
}

function stopTraining() {
    addLogEntry('There is no web-based training process to stop.');
}

async function updateTrainingStatus() {
    try {
        const response = await fetch('/api/training_status');
        const data = await response.json();
        if (data && data.status) {
            updateTrainingProgressUI(data);
            if (data.message) addLogEntry(data.message);
        } else {
            setOfflineStatus();
        }
    } catch (error) {
        console.error('Could not read training status:', error);
        setOfflineStatus();
    }
}

function initializeChart() {
    const canvas = document.getElementById('trainingChart');
    if (!canvas || typeof Chart === 'undefined') return;
    trainingChart = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
            labels: [],
            datasets: [
                { label: 'Accuracy', data: [], borderColor: '#28a745', backgroundColor: 'rgba(40, 167, 69, 0.1)', tension: 0.4 },
                { label: 'Loss', data: [], borderColor: '#dc3545', backgroundColor: 'rgba(220, 53, 69, 0.1)', tension: 0.4, yAxisID: 'y1' }
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: { type: 'linear', display: true, position: 'left', max: 100, min: 0 },
                y1: { type: 'linear', display: true, position: 'right', max: 2, min: 0, grid: { drawOnChartArea: false } }
            },
            plugins: { legend: { position: 'top' } }
        }
    });
}

function downloadModel() {
    addLogEntry('Requesting the configured model checkpoint.');
    window.location.href = '/api/download_model';
}

document.addEventListener('DOMContentLoaded', function () {
    initializeChart();
    updateTrainingStatus();
    addLogEntry('Loading the latest offline training status...');
    const start = document.getElementById('startTraining');
    const stop = document.getElementById('stopTraining');
    const pause = document.getElementById('pauseTraining');
    if (start) start.addEventListener('click', startTraining);
    if (stop) stop.addEventListener('click', stopTraining);
    if (pause) pause.addEventListener('click', pauseTraining);
    window.setInterval(updateTrainingStatus, 3000);
});
