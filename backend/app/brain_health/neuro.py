"""Deterministic neurophysiology features; never norm-based diagnoses or dosing."""

import numpy as np
from scipy.signal import welch

VERSION = "neuro-features-v1"
BANDS = {"delta": (1, 4), "theta": (4, 8), "alpha": (8, 13), "beta": (13, 30), "gamma": (30, 45)}


def eeg_features(samples, sampling_hz, unit, channel_names):
    x = np.asarray(samples, dtype=float)
    if (
        unit not in {"V", "uV"}
        or x.ndim != 2
        or len(channel_names) != x.shape[0]
        or not 1 <= len(x) <= 32
    ):
        raise ValueError("Explicit V/uV channels×samples matrix and unique channel names required")
    if (
        len(set(channel_names)) != len(channel_names)
        or not np.isfinite(x).all()
        or sampling_hz < 100
        or x.shape[1] < sampling_hz * 10
    ):
        raise ValueError("Finite unique channels, >=100Hz and >=10 seconds required")
    volts = x if unit == "V" else x * 1e-6
    frequency, psd = welch(
        volts, fs=sampling_hz, nperseg=min(x.shape[1], int(sampling_hz * 4)), axis=1
    )
    total = np.trapezoid(
        psd[:, (frequency >= 1) & (frequency <= 45)],
        frequency[(frequency >= 1) & (frequency <= 45)],
        axis=1,
    )
    channels = {}
    for i, name in enumerate(channel_names):
        bands = {}
        for band, (low, high) in BANDS.items():
            mask = (frequency >= low) & (frequency < high)
            power = float(np.trapezoid(psd[i, mask], frequency[mask]))
            bands[band] = {
                "absolute": power,
                "unit": "V^2",
                "relative": power / total[i] if total[i] > 0 else None,
            }
        channels[name] = {
            "bands": bands,
            "peak_to_peak_uV": float(np.ptp(volts[i]) * 1e6),
            "flat": bool(np.std(volts[i]) < 1e-10),
            "amplitude_artifact_fraction": float(np.mean(np.abs(volts[i]) > 150e-6)),
        }
    return {
        "version": VERSION,
        "channels": channels,
        "sampling_hz": sampling_hz,
        "duration_s": x.shape[1] / sampling_hz,
        "reference": "must be supplied by acquisition protocol",
        "clinical_interpretation": None,
        "limitations": "Welch powers are descriptive; no normative qEEG database, diagnosis, source localization or validated disease classifier",
    }


def erp_features(epochs, sampling_hz, tmin, unit, baseline=(-0.2, 0), window=(0.25, 0.5)):
    x = np.asarray(epochs, dtype=float)
    if (
        x.ndim != 3
        or x.shape[0] < 10
        or not np.isfinite(x).all()
        or unit not in {"V", "uV"}
        or sampling_hz < 100
    ):
        raise ValueError(
            "At least 10 finite trials×channels×samples with explicit units and sampling rate required"
        )
    times = tmin + np.arange(x.shape[-1]) / sampling_hz
    b = (times >= baseline[0]) & (times < baseline[1])
    w = (times >= window[0]) & (times <= window[1])
    if b.sum() < 2 or w.sum() < 2:
        raise ValueError("Epoch does not cover prespecified baseline and measurement window")
    volts = x if unit == "V" else x * 1e-6
    corrected = volts - volts[:, :, b].mean(axis=-1, keepdims=True)
    evoked = corrected.mean(0)
    feature = evoked[:, w].mean(axis=-1) * 1e6
    error = corrected[:, :, w].mean(axis=-1).std(axis=0, ddof=1) / np.sqrt(len(x)) * 1e6
    return {
        "version": VERSION,
        "n_trials": len(x),
        "mean_amplitude_uV": feature.tolist(),
        "trial_sem_uV": error.tolist(),
        "window_s": list(window),
        "baseline_s": list(baseline),
        "clinical_interpretation": None,
        "limitations": "Window is prespecified; component identity, artifacts, electrode reference and task performance need protocol review",
    }


def fnirs_features(samples, sampling_hz, unit, chromophore):
    x = np.asarray(samples, dtype=float)
    if (
        unit not in {"mol/L", "uM"}
        or chromophore not in {"HbO", "HbR"}
        or x.ndim != 2
        or not np.isfinite(x).all()
        or sampling_hz <= 0
        or x.shape[1] < sampling_hz * 20
    ):
        raise ValueError("Explicit hemoglobin concentration, chromophore and >=20 seconds required")
    concentration = x * 1e6 if unit == "mol/L" else x
    return {
        "version": VERSION,
        "chromophore": chromophore,
        "mean_uM": concentration.mean(1).tolist(),
        "sd_uM": concentration.std(1).tolist(),
        "duration_s": x.shape[1] / sampling_hz,
        "clinical_interpretation": None,
        "limitations": "Processed concentration only; raw intensity needs optode geometry, wavelengths, optical density, pathlength and motion/short-separation processing; no neuronal-activity inference",
    }


def hrv_features(rr_ms):
    rr = np.asarray(rr_ms, dtype=float)
    if rr.ndim != 1 or not np.isfinite(rr).all() or len(rr) < 200 or rr.sum() < 300000:
        raise ValueError("At least five minutes of finite NN intervals required")
    artifacts = (rr < 300) | (rr > 2000)
    if artifacts.mean() > 0.05:
        raise ValueError("Too many implausible intervals; review artifacts before HRV")
    if artifacts.any():
        raise ValueError("Artifact correction must be explicit, not silent removal")
    return {
        "version": VERSION,
        "rmssd_ms": float(np.sqrt(np.mean(np.diff(rr) ** 2))),
        "sdnn_ms": float(rr.std(ddof=1)),
        "mean_hr_bpm": float(60000 / rr.mean()),
        "duration_s": float(rr.sum() / 1000),
        "clinical_interpretation": None,
        "limitations": "NN-derived HRV is methodology-dependent; respiration, ectopy, medication, posture and recording conditions affect interpretation; no stress score",
    }


def compare_recordings(a, b):
    keys = ["modality", "processing_version"]
    if (
        any(getattr(a, k) != getattr(b, k) for k in keys)
        or a.protocol != b.protocol
        or a.device != b.device
    ):
        return {
            "status": "not_comparable",
            "reason": "Modality, algorithm, device methodology or protocol changed",
            "clinical_effect": None,
        }
    if a.quality.get("status") != "accepted" or b.quality.get("status") != "accepted":
        return {
            "status": "not_comparable",
            "reason": "Measurement quality not accepted",
            "clinical_effect": None,
        }

    def numeric_leaves(value, prefix=""):
        if isinstance(value, dict):
            return {
                k: v
                for key, child in value.items()
                for k, v in numeric_leaves(child, f"{prefix}.{key}".lstrip(".")).items()
            }
        if isinstance(value, list):
            return {
                k: v
                for i, child in enumerate(value)
                for k, v in numeric_leaves(child, f"{prefix}[{i}]").items()
            }
        if isinstance(value, (float, int)) and not isinstance(value, bool) and np.isfinite(value):
            return {prefix: float(value)}
        return {}

    first, second = numeric_leaves(a.features), numeric_leaves(b.features)
    differences = {k: second[k] - v for k, v in first.items() if k in second}
    return {
        "status": "descriptive_comparison",
        "differences": differences,
        "clinical_effect": None,
        "limitations": "Pre/post change is not treatment causation or a clinical norm comparison",
    }


def inspect_raw_file(path, format):
    import mne

    if format == "edf":
        raw = mne.io.read_raw_edf(path, preload=False, verbose="ERROR")
    elif format == "snirf":
        raw = mne.io.read_raw_snirf(path, preload=False, verbose="ERROR")
    else:
        raise ValueError("Only explicit EDF or SNIRF parser supported")
    return {
        "channel_names": raw.ch_names,
        "sampling_hz": float(raw.info["sfreq"]),
        "n_samples": int(raw.n_times),
        "status": "metadata_parsed_requires_review",
        "library": "MNE-Python",
        "clinical_interpretation": None,
    }
