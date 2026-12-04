"""Helper functions for displaying message boxes"""
from PyQt6.QtWidgets import QMessageBox


def error(message, info=None, details=None):
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Icon.Critical)
    msg.setWindowTitle("Errors occured")
    msg.setText(message)
    if info:
        msg.setInformativeText(info)
    if details:
        msg.setDetailedText(details)
    msg.exec()


def ignored(message, info=None, details=None):
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Icon.Critical)
    msg.setWindowTitle("Ignored datasets")
    msg.setText(message)
    if info:
        msg.setInformativeText(info)
    if details:
        msg.setDetailedText(details)
    msg.exec()


def nothing_todo(message="Nothing to do!"):
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Icon.Warning)
    msg.setText(message)
    msg.setWindowTitle("Warning")
    msg.exec()


def success(message, details=None):
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Icon.Information)
    msg.setWindowTitle("Success")
    msg.setText(message)
    if details:
        msg.setDetailedText(details)
    msg.exec()
