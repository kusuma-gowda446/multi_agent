# 06. Imaging

**Job:** turn medical images into **typed, calibrated findings** in the case graph, or say clearly that the image could not be used.

**Phase:** imaging is **not** in the first build. Start with chest X-ray (CXR) once the text and lab pipeline works ([ROADMAP.md](ROADMAP.md)).

---

## 1. Pipeline

```
image ──> intake ──> de-identify ──> router ──> specialist model ──> safety gate ──> reconcile ──> case graph
```

### 1.1 Intake

- **DICOM** from PACS (X-ray, CT, MRI)
- **JPEG / PNG** for skin photos and fundus images. These are usually *not* DICOM. Capture metadata separately: body site, device, date, who took the photo.

### 1.2 De-identify

- Clean the DICOM header and private tags.
- Remove burned-in text from the pixels (e.g. `presidio-image-redactor`). Validate this on our own devices.
- See [03-privacy-security.md](03-privacy-security.md).

### 1.3 Router

Do **not** trust the DICOM tags alone. Modality and body-part tags are often wrong or missing.

1. Read the tags (modality, body part, view position).
2. Run a small **view classifier**, e.g. "frontal CXR / lateral CXR / not a CXR".
3. If the two disagree, mark the study "needs human routing". Do not guess.

### 1.4 Specialist models

| Study | Example starting point | Notes |
|-------|------------------------|-------|
| Chest X-ray | `torchxrayvision` pretrained DenseNet / ResNet (trained on NIH, CheXpert, MIMIC-CXR, PadChest and others) | **Research only.** The library says "not for medical use". Validate on our own data. |
| Skin | Model trained or fine-tuned with MONAI / PyTorch on a dataset that includes **darker skin tones** | Many public skin datasets are mostly lighter skin. Check this before use. |
| Fundus | Diabetic retinopathy models | Needs our camera types in validation |
| CT / MRI | Out of scope for now | 3D studies need different models and much more validation |

Each model's output labels must be **mapped to SNOMED CT** concepts so they fit the graph.

### 1.5 Safety gate (before anything enters the graph)

| Check | What it does | If it fails |
|-------|-------------|-------------|
| **Quality** | Exposure, rotation, cropping, resolution | Mark "poor quality, not analysed" |
| **OOD detection** | Is this image like the training data? (e.g. distance in feature space, or an autoencoder reconstruction error) | Mark "outside model's experience" |
| **Calibration** | Convert raw scores to calibrated probabilities (temperature scaling or isotonic regression), fitted on **local** validation images | If no local calibration exists, the model cannot post findings |
| **Population check** | Patient age within the model's validated range | Mark "not validated for this patient" |

Only outputs that pass every check become `ImagingFinding` nodes at trust tier **T5**.

### 1.6 Reconcile (Imaging Reconciler verifier)

Rules, in order:
1. If a **radiologist report** exists, it wins (tier T3). The model output is shown beside it.
2. If the model and the report disagree, show both and flag it. Never hide the disagreement.
3. If there is no report, the model finding is shown as "model-derived, not reviewed by a radiologist".

## 2. How imaging changes scores

An imaging finding is used like any other finding: it needs a likelihood ratio.
- The LR for a **model** finding comes from the model's **local validation** (its sensitivity and specificity at the chosen threshold), not from the literature on radiologists.
- Example: if the model says "consolidation present" with local sensitivity 0.75 and specificity 0.90, then LR+ = 0.75 / 0.10 = 7.5 for *model-detected consolidation*. This is different from the LR for consolidation confirmed by a radiologist.

The raw model confidence is **never** used directly as a probability of disease.

## 3. Heat maps (Grad-CAM): handle with care

- Saporta et al. (*Nature Machine Intelligence*, 2022) found that all seven saliency methods they tested, including Grad-CAM, localised chest X-ray findings **significantly worse than human experts**.
- Heat maps can make wrong answers look convincing and increase automation bias.

**Rule:** heat maps are **hidden by default**. If shown, they carry the label "where the model looked, not proof of a finding". They are never used as evidence.

## 4. Imaging evaluation (per model, on local data)

- AUROC, sensitivity and specificity at the operating threshold, per finding
- Calibration (ECE, reliability diagram)
- Performance by subgroup: age, sex, device or scanner, inpatient vs outpatient
- OOD gate: how many in-scope images it wrongly blocks, and how many out-of-scope images it catches
- Agreement with radiologist reports

Every model and version goes into the **model registry** with its training data summary, validation results, intended use and known limits.
