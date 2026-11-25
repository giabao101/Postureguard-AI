"""Keypoint tổng hợp dùng chung cho các test (không phải file test — unittest không tự chạy)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_pose_algorithms import HEAD, UPPER, good_person, no_hips, rotate  # noqa: E402,F401
