"""Test hdf5 logs history"""
import dclab
import numpy as np
import pytest

from dckit import history

from helper_methods import retrieve_data


def test_append_history():
    h5path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")

    newlog = {"peter": "hans",
              "golem": 2}
    history.append_history(h5path, hdict=newlog)

    hlist = history.read_history(h5path)
    assert hlist[0] == newlog

    with dclab.new_dataset(h5path) as ds:
        assert "dckit-history" in ds.logs


def test_multiple():
    h5path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")

    newlog = {"peter": "hans",
              "golem": 2}
    history.append_history(h5path, hdict=newlog)

    newlog2 = {"peter2": "hans",
               "golem": 4}
    history.append_history(h5path, hdict=newlog2)

    hlist = history.read_history(h5path)
    assert hlist[0] == newlog
    assert hlist[1] == newlog2


def test_numpy_values():
    """Metadata from HDF5 attributes may be numpy scalars"""
    h5path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    newlog = {"name": "update metadata",
              "old": {"online_contour:no absdiff": np.bool_(True),
                      "setup:flow rate": np.float32(0.5),
                      "experiment:run index": np.int64(3)}}
    history.append_history(h5path, hdict=newlog)
    hlist = history.read_history(h5path)
    assert hlist[0]["old"] == {"online_contour:no absdiff": True,
                               "setup:flow rate": 0.5,
                               "experiment:run index": 3}


def test_previous_history_kept_on_error():
    """The history must not be lost if the new entry cannot be written"""
    h5path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    newlog = {"peter": "hans"}
    history.append_history(h5path, hdict=newlog)
    with pytest.raises(TypeError, match="not JSON serializable"):
        history.append_history(h5path, hdict={"peter": object()})
    assert history.read_history(h5path) == [newlog]


def test_unicode():
    h5path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")

    newlog = {"peter": "häns",
              "golem": 2}
    history.append_history(h5path, hdict=newlog)

    hlist = history.read_history(h5path)
    assert hlist[0] == newlog

    with dclab.new_dataset(h5path) as ds:
        assert "dckit-history" in ds.logs


if __name__ == "__main__":
    # Run all tests
    _loc = locals()
    for _key in sorted(_loc.keys()):
        if _key.startswith("test_") and callable(_loc[_key]):
            _loc[_key]()
