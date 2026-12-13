"""Write output files without overwriting or losing existing files

dclab deletes existing files at the output path before writing. DCKit
therefore lets dclab write to unique temporary files next to the final
output files. These are only moved to their final location after the
task succeeded, and existing files are never overwritten unless
explicitly requested.
"""
import contextlib
import os
import pathlib
import shutil
import tempfile


class OutputExistsError(FileExistsError):
    """Raised when an output file already exists"""


def get_temp_path(path_final):
    """Create a unique, empty temporary .rtdc file next to `path_final`"""
    path_final = pathlib.Path(path_final)
    fd, name = tempfile.mkstemp(prefix=f"{path_final.stem}_dckit-temp-",
                                suffix=".rtdc",
                                dir=path_final.parent)
    os.close(fd)
    return pathlib.Path(name)


def remove_temp_path(path_temp):
    """Remove a temporary file and the temporary file of dclab"""
    path_temp = pathlib.Path(path_temp)
    path_temp.unlink(missing_ok=True)
    # dclab writes to "*.rtdc~" before renaming to "*.rtdc"
    path_temp.with_suffix(".rtdc~").unlink(missing_ok=True)


def check_output_path(path_final, paths_in=()):
    """Make sure that `path_final` does not exist and is no input file

    Raises
    ------
    OutputExistsError
        if `path_final` exists
    """
    path_final = pathlib.Path(path_final)
    for pp in paths_in:
        if path_final.exists() and path_final.samefile(pp):
            raise OutputExistsError(
                f"The output file '{path_final}' is an input file!")
    if path_final.exists():
        raise OutputExistsError(
            f"The output file '{path_final}' already exists! DCKit does "
            "not overwrite existing files. Please choose a different "
            "output directory or file name, or remove the file.")


@contextlib.contextmanager
def safe_output_file(path_final, overwrite=False):
    """Context manager for writing an output file

    Yields the path of a unique temporary file in the directory of
    `path_final` (dclab may delete and recreate it). After the context
    exits without an exception, the temporary file is moved to
    `path_final`. If an exception occurs, the temporary file is
    removed and `path_final` is not touched.

    Parameters
    ----------
    path_final: pathlib.Path
        Final output path
    overwrite: bool
        Whether to replace `path_final` if it exists (the file
        permissions of the existing file are kept). Otherwise,
        :class:`OutputExistsError` is raised if `path_final` exists
        before or after the task.
    """
    path_final = pathlib.Path(path_final)
    if not overwrite:
        check_output_path(path_final)
    path_temp = get_temp_path(path_final)
    try:
        yield path_temp
        if path_final.exists():
            if overwrite:
                shutil.copymode(path_final, path_temp)
            else:
                check_output_path(path_final)
        path_temp.replace(path_final)
    finally:
        remove_temp_path(path_temp)


@contextlib.contextmanager
def safe_output_directory(path_out):
    """Context manager for writing several output files to a directory

    Yields a unique temporary directory in `path_out`. After the
    context exits without an exception, all files in the temporary
    directory are moved to `path_out`, but only if none of them exists
    in `path_out` (otherwise :class:`OutputExistsError` is raised and
    no file is moved). The temporary directory is always removed.
    The final path of a file `pp` written to the temporary directory
    is `path_out / pp.name`.
    """
    path_out = pathlib.Path(path_out)
    path_temp = pathlib.Path(tempfile.mkdtemp(prefix=".dckit-temp-",
                                              dir=path_out))
    try:
        yield path_temp
        paths = sorted(path_temp.iterdir())
        for pp in paths:
            check_output_path(path_out / pp.name)
        for pp in paths:
            pp.replace(path_out / pp.name)
    finally:
        shutil.rmtree(path_temp, ignore_errors=True)
