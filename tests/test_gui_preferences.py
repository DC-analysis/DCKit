from dclab.rtdc_dataset.feat_temp import deregister_all
from PyQt6 import QtCore
import pytest

from dckit.main import DCKit
from dckit.preferences import Preferences


@pytest.fixture(autouse=True)
def cleanup_settings():
    yield
    deregister_all()
    settings = QtCore.QSettings()
    settings.remove("included features")
    settings.remove("feature scalar peter_scalar")
    settings.remove("feature scalar paul_non_scalar")


def test_preferences_apply_features(qtbot):
    """Features added in the preferences are stored in the settings"""
    mw = DCKit()
    qtbot.addWidget(mw)
    dlg = Preferences(mw)
    qtbot.addWidget(dlg)
    dlg.ui.listWidget_features.clear()
    dlg.on_feature_add(feat="peter_scalar", scalar=True)
    dlg.on_feature_add(feat="paul_non_scalar", scalar=False)
    dlg.btn_apply.click()
    settings = QtCore.QSettings()
    assert settings.value("included features") == \
        "paul_non_scalar,peter_scalar"
    assert settings.value("feature scalar peter_scalar") == "1"
    assert settings.value("feature scalar paul_non_scalar") == "0"
    # the dialog was reloaded from the settings
    lw = dlg.ui.listWidget_features
    assert sorted(lw.item(ii).text() for ii in range(lw.count())) == [
        "paul_non_scalar (non-scalar)", "peter_scalar (scalar)"]
