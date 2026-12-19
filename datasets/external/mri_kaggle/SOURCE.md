# MRI sample images (real, de-identified)

- Source: Kaggle dataset `lavishalakhmani/mri-dataset` (https://www.kaggle.com/datasets/lavishalakhmani/mri-dataset).
- Licence: Apache 2.0, as shown in the Kaggle API metadata on 2026-12-19. The dataset page gives no description or provenance.
- Contents of the full zip (30 MB): one brain MRI study (ST000001), 6 series, 234 DICOM files plus 234 JPG exports,
  a 2-page report (`Brain_MRI_5.pdf`) and a CSV listing images per series.
- Downloaded here on 2026-12-19, using HTTP range requests so the rest of the zip was never fetched:
  - the report PDF and CSV
  - 4 JPGs from each of the 6 series (24 images, about 1.8 MB)
  - no DICOM files
- Checked before use:
  - The report contains age, sex and race only: no name, hospital, dates or IDs.
  - The JPGs have no burned-in text.
- These are real (de-identified) images of one person. The user made this exception to the
  synthetic-only rule (O1) on 2026-12-19, for display on film-sheet photos only.
- The images are never sent to an LLM and never interpreted by CLINEXUS.

| Series | Sequence (as seen) |
|---|---|
| SE000001 | Axial T2 |
| SE000002 | Coronal survey |
| SE000003 | Sagittal T1 |
| SE000004 | Axial FLAIR |
| SE000005 | Axial DWI |
| SE000006 | Coronal T2 |
