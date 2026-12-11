"""Paso 7.3.1: explicit development configuration for the test session only. The synthetic
identities of the Node contract are enabled here, never by default in the services."""
import os

os.environ.setdefault("SIA_ENTORNO", "desarrollo")
os.environ.setdefault("SIA_AUTORIZACION_DESARROLLO", "1")
os.environ.setdefault("SIA_PERIODO_SIDINACC", "2026")
