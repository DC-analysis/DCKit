import pathlib
import tempfile

import pytest

from dckit import meta_tool


def test_get_flow_rate_tdms_from_file_name():
    """Without the M1_para.ini file, the flow rate is taken from the name"""
    tdir = pathlib.Path(tempfile.mkdtemp(prefix="dckit_meta_tool_"))
    path = tdir / "M1_0.040000ul_s.tdms"
    path.touch()
    with pytest.warns(UserWarning, match="trying to manually find flow rate"):
        assert meta_tool.get_flow_rate(path) == 0.04
