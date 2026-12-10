import json
from pathlib import Path

import numpy as np
import pytest

ML = Path(__file__).resolve().parents[1]
RAW = ML.parent / "backend" / "data" / "raw" / "mendeley_3v9mcsvcd2"
ARTIFACT = ML / "artifacts" / "localization_model.joblib"
METADATA = ML / "artifacts" / "model_metadata.json"

needs_raw = pytest.mark.skipif(not (RAW / "APS_Positions.txt").exists(), reason="real dataset not downloaded")
needs_artifact = pytest.mark.skipif(not ARTIFACT.exists(), reason="model not trained/exported yet")


@pytest.fixture(scope="session")
def ds():
    from bleloc.dataset import load_dataset
    return load_dataset(RAW)


@pytest.fixture(scope="session")
def metadata():
    return json.loads(METADATA.read_text(encoding="utf-8"))


@pytest.fixture
def toy_predictor():
    """SYNTHETIC fixture (not dataset results): 3 anchors, 2 rooms, KNN trained on hand-made fingerprints."""
    from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor

    from bleloc.features import FeatureBuilder
    from bleloc.predictor import LocalizationPredictor
    R = np.array([[-60, -80, np.nan], [-62, -82, np.nan], [np.nan, -60, -75], [np.nan, -61, -70]], float)
    rooms = np.array(["1", "1", "2", "2"])
    xy = np.array([[1.0, 1.0], [1.5, 1.0], [8.0, 2.0], [8.5, 2.5]])
    fb = FeatureBuilder().fit(R)
    F = fb.transform(R)
    return LocalizationPredictor(["WAP1", "WAP2", "WAP3"], fb,
                                 KNeighborsClassifier(n_neighbors=1).fit(F, rooms),
                                 KNeighborsRegressor(n_neighbors=1).fit(F, xy), "uncalibrated_score")
