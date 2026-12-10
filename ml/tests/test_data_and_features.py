"""ML01-ML08: dataset availability/schema, anchor ordering, missing values, leakage, split integrity."""
import numpy as np
import pytest
from conftest import needs_raw

from bleloc.dataset import SENTINEL, TARGET_COLUMNS, canonical_anchor_order, parse_anchor_positions
from bleloc.evaluation import assert_disjoint, device_holdout, group_folds, position_holdout
from bleloc.features import FeatureBuilder


@needs_raw
def test_ml01_ml02_real_dataset_schema_and_checksums(ds):
    assert ds.checksum_ok
    assert len(ds.df) == 15881 and ds.df.DEVICE.nunique() == 11
    assert ds.df.LABEL.nunique() == 160 and ds.df.ROOM_ID.nunique() == 14
    assert ds.df[ds.anchor_ids].isna().any().all()  # sentinel converted to NaN in every anchor column
    assert not (ds.df[ds.anchor_ids] == SENTINEL).any().any()


@needs_raw
def test_ml03_anchor_order_stable_and_matches_positions(ds):
    assert ds.anchor_ids == [f"WAP{i}" for i in range(1, 16)]
    assert set(ds.anchor_positions) == set(ds.anchor_ids)


def test_ml03_order_independent_of_csv_column_order():
    a = canonical_anchor_order(["WAP11", "WAP2", "LABEL", "WAP1", "X"])
    b = canonical_anchor_order(["X", "WAP1", "WAP11", "WAP2", "LABEL"])
    assert a == b == ["WAP1", "WAP2", "WAP11"]


def test_anchor_positions_parsed_without_eval(tmp_path):
    p = tmp_path / "aps.txt"
    p.write_text("x = {'WAP1': [4.3 , 5.0 ], 'WAP2':[8.0,6.0]}\n__import__('os')", encoding="utf-8")
    assert parse_anchor_positions(p) == {"WAP1": (4.3, 5.0), "WAP2": (8.0, 6.0)}


def test_ml04_missing_values_fixed_and_indicators():
    R = np.array([[-60.0, np.nan], [np.nan, -70.0]])
    F = FeatureBuilder(missing="fixed", fill_value=-110, indicators=True).fit_transform(R)
    assert F.tolist() == [[-60, -110, 0, 1], [-110, -70, 1, 0]]


def test_ml08_median_fitted_on_training_only():
    train = np.array([[-60.0, -80.0], [-70.0, np.nan]])
    test = np.array([[np.nan, np.nan], [-10.0, -10.0]])
    fb = FeatureBuilder(missing="median", indicators=False).fit(train)
    assert fb.transform(test)[0].tolist() == [-65.0, -80.0]  # medians of TRAIN, unaffected by test rows


def test_extended_features_finite_even_when_all_missing():
    F = FeatureBuilder(feature_set="extended").fit_transform(np.array([[np.nan, np.nan], [-60.0, -70.0]]))
    assert np.isfinite(F).all()


@needs_raw
def test_ml06_no_target_or_device_information_in_features(ds):
    assert not set(ds.anchor_ids) & set(TARGET_COLUMNS + ("DEVICE",))
    F = FeatureBuilder().fit_transform(ds.rssi_matrix())
    assert F.shape[1] == 2 * len(ds.anchor_ids)  # RSSI + missing indicators only


@needs_raw
def test_ml07_split_integrity(ds):
    dev, lab, room = ds.device.astype(str), ds.label.astype(str), ds.room.astype(str)
    train_d, test_d = device_holdout(dev, 3, 42)
    assert (train_d, test_d) == device_holdout(dev, 3, 42)  # deterministic
    assert_disjoint(train_d, test_d, "device")
    m = np.isin(dev, train_d)
    for tr, va in group_folds(dev[m], 4):
        assert_disjoint(dev[m][tr], dev[m][va], "device")
    held = position_holdout(lab, room, 0.2, 42)
    assert_disjoint(lab[~np.isin(lab, held)], held, "position")
    # every room keeps training positions
    assert set(room[~np.isin(lab, held)]) == set(room)


def test_assert_disjoint_raises():
    with pytest.raises(AssertionError):
        assert_disjoint(["a", "b"], ["b"], "device")
