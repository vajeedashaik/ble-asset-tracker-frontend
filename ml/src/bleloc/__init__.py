"""BLE RSSI fingerprinting localization engine.

Runtime (inference) modules: features, predictor. They depend only on numpy and scikit-learn so the backend can
unpickle the exported bundle. Training/evaluation modules (dataset, baselines, models, train, ...) also use pandas,
scipy and matplotlib.
"""
__version__ = "1.0.0"
