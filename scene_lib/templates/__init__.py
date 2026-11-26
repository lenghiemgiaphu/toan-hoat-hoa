"""Bốn mẫu cảnh G1. Import ở đây cần Manim."""
from pipeline.scene_lib.templates.area_under_curve import AreaUnderCurve
from pipeline.scene_lib.templates.graph_function import GraphFunction
from pipeline.scene_lib.templates.pythagoras import PythagorasProof
from pipeline.scene_lib.templates.vector_add import VectorAdd

ALL_TEMPLATES = (AreaUnderCurve, PythagorasProof, VectorAdd, GraphFunction)
TEMPLATES_BY_NAME = {cls.__name__: cls for cls in ALL_TEMPLATES}
