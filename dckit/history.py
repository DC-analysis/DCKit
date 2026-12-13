import json
import numbers
import pathlib

import dclab
import numpy as np


def append_history(path, hdict):
    """Append DCKit history to an .rtdc file

    Parameters
    ----------
    path: str or pathlib.Path
        Path to .rtdc file
    hdict: dict
        History element (not the full history)
    """
    path = pathlib.Path(path)
    hlist = read_history(path)
    hlist.append(hdict)
    write_history(path, hlist)


def default_json_converter(obj):
    """is a function that should return a serializable version
    of obj or raise TypeError.
    """
    if isinstance(obj, np.generic):
        # numpy scalars, e.g. `np.bool_` or `np.float32` from HDF5 attributes
        return obj.item()
    elif isinstance(obj, numbers.Integral):
        return int(obj)
    elif isinstance(obj, bytes):
        return obj.decode("utf-8")
    else:
        raise TypeError(
            f"Object of type '{type(obj)}' is not JSON serializable")


def read_history(path):
    """Read DCKit history from an .rtdc file

    Parameters
    ----------
    path: str or pathlib.Path
        Path to .rtdc file

    Returns
    -------
    hlist: list of dicts
        Full history (containing history elements)
    """
    path = pathlib.Path(path)
    with dclab.new_dataset(path) as ds:
        if "dckit-history" in ds.logs:
            hdump = ds.logs["dckit-history"]
            hlist = json.loads("\n".join(hdump))
        else:
            hlist = []
    return hlist


def write_history(path, hlist):
    """Write DCKit history to .rtdc file

    Parameters
    ----------
    path: str or pathlib.Path
        Path to .rtdc file
    hlist: list of dicts
        Full history (containing history elements)
    """
    path = pathlib.Path(path)
    # Serialize the history before touching the file, so that the
    # previous history is not lost if this fails.
    hlog = json.dumps(hlist,
                      sort_keys=True,
                      indent=2,
                      default=default_json_converter,
                      ).split("\n")
    with dclab.RTDCWriter(path) as hw:
        # replace the previous log
        logs = hw.h5file.require_group("logs")
        if "dckit-history" in logs:
            del logs["dckit-history"]
        hw.store_log("dckit-history", hlog)
