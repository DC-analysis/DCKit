import pathlib
import tempfile

import h5py
import pytest

from dckit import meta_tool

from helper_methods import retrieve_data


def test_get_flow_rate_tdms_from_file_name():
    """Without the M1_para.ini file, the flow rate is taken from the name"""
    tdir = pathlib.Path(tempfile.mkdtemp(prefix="dckit_meta_tool_"))
    path = tdir / "M1_0.040000ul_s.tdms"
    path.touch()
    with pytest.warns(UserWarning, match="trying to manually find flow rate"):
        assert meta_tool.get_flow_rate(path) == 0.04


def test_get_event_count_tdms():
    path = retrieve_data("rtdc_data_traces_video.zip")
    # without M1_log.ini, the events are counted in the .tdms file
    ec_tdms = meta_tool.get_event_count_quick(path)
    assert ec_tdms > 0
    # The "Events" entry in M1_log.ini takes precedence
    logf = path.with_name("M1_log.ini")
    logf.write_text("[General]\nEvents: 42\n")
    assert meta_tool.get_event_count_quick(path) == 42
    # without the "Events" entry, the .tdms file is used
    logf.write_text("[General]\nSomething: 42\n")
    assert meta_tool.get_event_count_quick(path) == ec_tdms


@pytest.mark.parametrize("function", [meta_tool.get_chip_region,
                                      meta_tool.get_event_count_quick,
                                      meta_tool.get_flow_rate,
                                      meta_tool.get_run_index,
                                      meta_tool.get_sample_name,
                                      ])
def test_unsupported_file_format(function):
    path = pathlib.Path(tempfile.mkdtemp(prefix="dckit_meta_tool_")) / "a.txt"
    path.touch()
    with pytest.raises(ValueError, match="must be an .rtdc or .tdms file"):
        function(path)


def test_find_data_sorted_by_run_index():
    """M2 is sorted before M10 (run index from the .rtdc metadata)"""
    path = retrieve_data("rtdc_data_hdf5_rtfdc.zip")
    paths = []
    for run_index in [10, 2, 1]:
        pp = path.with_name(f"data_{run_index}.rtdc")
        pp.write_bytes(path.read_bytes())
        with h5py.File(pp, "a") as h5:
            h5.attrs["experiment:run index"] = run_index
        paths.append(pp)
    path.unlink()
    found = meta_tool.find_data(path.parent)
    assert [pp.name for pp in found] == ["data_1.rtdc", "data_2.rtdc",
                                         "data_10.rtdc"]
