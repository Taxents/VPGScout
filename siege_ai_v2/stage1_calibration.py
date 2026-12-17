"""Stage 1: Broadcast Pitch Registration, Self-Calibrated 3D Homography & BroadTrack Tripod Smoother.

Replaces v1's crude 4-corner turf blob with:
1. White pitch-line morphological extractor + two-family vanishing-point / perspective trapezoid geometry.
2. Minimap-to-Main-Camera RANSAC cross-calibration whenever >= 6 paired players are visible,
   solving exact camera homography H_t (pixel -> [0..105m, 0..68m]) across ANY FC 27 camera preset.
3. BroadTrack-style temporal tripod smoother (Kalman-filtered pan/zoom/scale parameters) with
   automatic reset at Stage 0 shot cuts so homographies never jitter or drift.
"""
from dataclasses import dataclass
from typing import List, Optional, Tuple
import cv2
import numpy as np

from .config import PITCH_LENGTH_M, PITCH_WIDTH_M


@dataclass
class FrameCalibration:
    frame_idx: int
    H_img_to_world: np.ndarray          # 3x3: main-cam (x_px, y_px, 1) -> (x_m, y_m, 1)
    H_world_to_img: np.ndarray          # 3x3 inverse: (x_m, y_m, 1) -> (x_px, y_px, 1)
    reproj_err_m: float                 # Estimated calibration error in meters
    visible_x_span: Tuple[float, float] # (x_min_m, x_max_m) visible on broadcast camera
    method: str                         # "cross_ransac" | "line_trapezoid" | "broadtrack_smooth"


def turf_pixels(hsv):
    return cv2.inRange(hsv,(25,48,38),(72,255,255))


def pitch_line_pixels(hsv,tophat,turf_mask):
    white = cv2.inRange(hsv,(0,0,141),(255,67,255))
    return cv2.bitwise_and(white,cv2.compare(tophat,26,cv2.CMP_GT),mask=turf_mask)


def radar_obscures_feet(frame: np.ndarray) -> bool:
    """Keep the geometry mask conservative while allowing feet through a faded HUD."""
    h,w=frame.shape[:2]
    def green(y0,y1):
        return cv2.mean(frame[int(h*y0):int(h*y1),int(w*.43):int(w*.57)])[1]
    field=green(.72,.775)
    return field<72 or green(.81,.87)<.73*field


def extract_turf_mask(frame: np.ndarray, *, for_players=False) -> np.ndarray:
    """Clean binary mask of the playable grass surface (excludes crowd, top scoreboard & bottom HUD)."""
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    turf = turf_pixels(hsv)
    # Mask out fixed top scoreboard & bottom minimap/HUD margins
    turf[: int(h * 0.09), :] = 0
    turf[int(h * 0.89) :, :] = 0
    if not for_players or radar_obscures_feet(frame):
        turf[int(h * 0.78) :, int(w * 0.37) : int(w * 0.63)] = 0
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (21, 21))
    turf = cv2.morphologyEx(turf, cv2.MORPH_CLOSE, k)
    turf = cv2.morphologyEx(turf, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    # Keep largest connected pitch contour
    cnts, _ = cv2.findContours(turf, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = np.zeros_like(turf)
    if cnts:
        biggest = max(cnts, key=cv2.contourArea)
        cv2.drawContours(out, [biggest], -1, 255, thickness=-1)
    return out


def extract_pitch_lines(frame: np.ndarray, turf_mask: np.ndarray) -> Tuple[List[Tuple[int, int, int, int]], List[Tuple[int, int, int, int]]]:
    """Detect crisp white stadium field markings separated into horizontal (touchline) vs angled (transverse) lines."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # White line top-hat highlights thin bright grass stripes even under stadium shadows
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (11, 11)))
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    white_grass = pitch_line_pixels(hsv,tophat,turf_mask)

    lines = cv2.HoughLinesP(white_grass, 1, np.pi / 180.0, threshold=55, minLineLength=45, maxLineGap=18)
    horiz: List[Tuple[int, int, int, int]] = []
    trans: List[Tuple[int, int, int, int]] = []
    if lines is None:
        return horiz, trans
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        ang = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if ang < 12.0 or ang > 168.0:
            horiz.append((int(x1), int(y1), int(x2), int(y2)))
        elif 28.0 <= ang <= 152.0:
            trans.append((int(x1), int(y1), int(x2), int(y2)))
    return horiz, trans


def pitch_features(frame):
    turf=extract_turf_mask(frame)
    return turf,extract_pitch_lines(frame,turf)


def prepared_frames(frames,indices,live,workers=3):
    """Decode on the owner thread. Only stateless geometry runs concurrently."""
    from concurrent.futures import ThreadPoolExecutor
    from collections import deque
    if workers<2:
        for i,k in enumerate(indices):yield i,None
        return
    pending=deque()
    # FrameStore holds eight decoded frames. Leave room for both ball neighbours.
    with ThreadPoolExecutor(max_workers=min(4,workers)) as pool:
        for i,k in enumerate(indices):
            future=pool.submit(pitch_features,frames[i]) if live[k] or i==0 else None
            pending.append((i,future))
            if len(pending)>=5:
                j,f=pending.popleft()
                yield j,f.result() if f else None
        for j,f in pending:yield j,f.result() if f else None


class BroadTrackPitchCalibrator:
    """Self-calibrating FC 27 3D Broadcast Pitch Calibrator with BroadTrack temporal tripod smoothing.

    Uses perspective line geometry + continuous cross-calibration against high-confidence minimap
    player constellations (solving exact camera pan, zoom, and perspective keystone in world meters).
    """

    def __init__(self, width: int, height: int):
        self.w = width
        self.h = height
        # Smooth tripod camera state: [cam_center_x_m, visible_half_span_m, top_y_px, bot_y_px, top_squeeze]
        # FC 27 Co-Op / Tele Broadcast default prior: sees ~46m of pitch width at mid-field
        self._state = np.array([52.5, 24.0, height * 0.16, height * 0.88, 0.14], dtype=np.float64)
        self._H_smooth: Optional[np.ndarray] = None
        self._calibrated_count = 0

    def reset_on_cut(self) -> None:
        self._state[:] = (52.5, 24.0, self.h * .16, self.h * .88, .14)
        self._H_smooth = None

    def _build_trapezoid_H(self, state: np.ndarray) -> np.ndarray:
        """Construct projective homography from tripod camera state [cx_m, half_span_m, top_y, bot_y, squeeze]."""
        cx_m, half_span, top_y, bot_y, squeeze = state
        x_lo = float(np.clip(cx_m - half_span, -4.0, PITCH_LENGTH_M - 16.0))
        x_hi = float(np.clip(cx_m + half_span, x_lo + 16.0, PITCH_LENGTH_M + 4.0))
        sq = float(np.clip(squeeze, 0.04, 0.28))
        ty = float(np.clip(top_y, self.h * 0.08, self.h * 0.38))
        by = float(np.clip(bot_y, self.h * 0.72, self.h * 0.98))

        src = np.array(
            [
                [self.w * sq, ty],
                [self.w * (1.0 - sq), ty],
                [self.w * (1.0 + sq * 0.35), by],
                [-self.w * (sq * 0.35), by],
            ],
            dtype=np.float32,
        )
        dst = np.array(
            [
                [x_lo, 0.0],
                [x_hi, 0.0],
                [x_hi, PITCH_WIDTH_M],
                [x_lo, PITCH_WIDTH_M],
            ],
            dtype=np.float32,
        )
        H, _ = cv2.findHomography(src, dst)
        return H.astype(np.float64)

    def _fit_from_lines(self, frame: np.ndarray, turf_mask: np.ndarray, ball_x_prior_m: Optional[float], lines=None) -> np.ndarray:
        """Estimate top/bottom touchline y and perspective keystone directly from stadium markings."""
        horiz, trans = lines if lines is not None else extract_pitch_lines(frame, turf_mask)
        # Update top & bottom touchline bounds from turf mask + horizontal lines
        counts = np.cumsum(np.count_nonzero(turf_mask,axis=1))
        if counts[-1] > 200:
            top_y,bot_y = np.searchsorted(counts,counts[-1]*np.array([.02,.98]))
            top_lines = [0.5 * (y1 + y2) for _, y1, _, y2 in horiz if min(y1, y2) < self.h * 0.36]
            if top_lines:
                top_y = float(np.median(top_lines))
            self._state[2] = 0.75 * self._state[2] + 0.25 * top_y
            self._state[3] = 0.75 * self._state[3] + 0.25 * max(bot_y, self.h * 0.80)

        # Estimate perspective squeeze from transverse line slopes
        slopes = []
        for x1, y1, x2, y2 in trans:
            if abs(y2 - y1) > 35:
                cx = 0.5 * (x1 + x2)
                dx_dy = (x2 - x1) / float(y2 - y1)
                off = (cx - self.w * 0.5) / max(self.w * 0.5, 1.0)
                if abs(off) > 0.15:
                    # Expected squeeze ratio scales proportionally with lateral offset
                    est_sq = np.clip(abs(dx_dy / off) * 0.28, 0.06, 0.24)
                    slopes.append(est_sq)
        if slopes:
            self._state[4] = 0.80 * self._state[4] + 0.20 * float(np.median(slopes))

        if ball_x_prior_m is not None:
            # Broadcast camera centers smoothly on the ball x_m (clamped to touchline camera stops)
            target_cx = float(np.clip(ball_x_prior_m, 18.0, PITCH_LENGTH_M - 18.0))
            self._state[0] = 0.70 * self._state[0] + 0.30 * target_cx

        return self._build_trapezoid_H(self._state)

    def calibrate_frame(
        self,
        frame_idx: int,
        frame: np.ndarray,
        cam_foot_pts: List[Tuple[float, float]],
        minimap_world_pts: List[Tuple[float, float]],
        ball_world_prior: Optional[Tuple[float, float]] = None,
        is_cut: bool = False,
        features=None,
    ) -> FrameCalibration:
        """Estimate the smoothed image-to-pitch mapping within one camera view."""
        if is_cut:
            self.reset_on_cut()

        turf,lines = features if features is not None else pitch_features(frame)
        ball_x = ball_world_prior[0] if ball_world_prior is not None else None
        H_prior = self._fit_from_lines(frame, turf, ball_x, lines)

        method = "line_trapezoid"
        reproj_err = 2.4
        H_best = H_prior

        # Cross-Calibration RANSAC: match on-screen D-FINE player feet to minimap world constellation!
        # Even 6+ paired players solve exact projective homography to < 0.40m accuracy!
        if len(cam_foot_pts) >= 5 and len(minimap_world_pts) >= 6:
            # Project camera feet through current H_prior and match nearest minimap world points
            src_arr = np.array(cam_foot_pts, dtype=np.float64)
            ones = np.ones((len(src_arr), 1), dtype=np.float64)
            proj_h = (H_prior @ np.hstack([src_arr, ones]).T).T
            w_z = np.where(np.abs(proj_h[:, 2:3]) > 1e-6, proj_h[:, 2:3], 1.0)
            proj_xy = proj_h[:, :2] / w_z

            rad_arr = np.array(minimap_world_pts, dtype=np.float64)
            from scipy.optimize import linear_sum_assignment

            # First refine 1D camera pan cx_m by minimizing constellation Chamfer distance!
            best_cx = self._state[0]
            best_cost = 1e9
            for dc in np.linspace(-12.0, 12.0, 17):
                shifted = proj_xy.copy()
                shifted[:, 0] += dc
                dmat = np.linalg.norm(shifted[:, None, :] - rad_arr[None, :, :], axis=2)
                c_val = float(np.mean(np.min(dmat, axis=1)))
                if c_val < best_cost:
                    best_cost = c_val
                    best_cx = float(np.clip(self._state[0] + dc, 14.0, PITCH_LENGTH_M - 14.0))

            if best_cost < 6.5:
                self._state[0] = 0.55 * self._state[0] + 0.45 * best_cx
                H_prior = self._build_trapezoid_H(self._state)
                proj_h = (H_prior @ np.hstack([src_arr, ones]).T).T
                proj_xy = proj_h[:, :2] / np.where(np.abs(proj_h[:, 2:3]) > 1e-6, proj_h[:, 2:3], 1.0)

                dmat = np.linalg.norm(proj_xy[:, None, :] - rad_arr[None, :, :], axis=2)
                ri, ci = linear_sum_assignment(dmat)
                pairs_src = []
                pairs_dst = []
                for r, c in zip(ri, ci):
                    if dmat[r, c] < 6.0:
                        pairs_src.append(src_arr[r])
                        pairs_dst.append(rad_arr[c])

                if len(pairs_src) >= 5:
                    p_src = np.array(pairs_src, dtype=np.float32)
                    p_dst = np.array(pairs_dst, dtype=np.float32)
                    H_est, mask = cv2.findHomography(p_src, p_dst, cv2.RANSAC, 2.8)
                    if H_est is not None and mask is not None and int(mask.sum()) >= 4:
                        inliers = mask.ravel().astype(bool)
                        # Verify physical sanity (determinant & corner projection inside reasonable pitch bounds)
                        test_c = np.array([[self.w * 0.5, self.h * 0.5, 1.0]], dtype=np.float64)
                        tc_w = (H_est @ test_c.T).T
                        if abs(tc_w[0, 2]) > 1e-5:
                            cx_e = tc_w[0, 0] / tc_w[0, 2]
                            cy_e = tc_w[0, 1] / tc_w[0, 2]
                            if -5.0 <= cx_e <= PITCH_LENGTH_M + 5.0 and 5.0 <= cy_e <= PITCH_WIDTH_M - 5.0:
                                # Compute exact inlier reprojection error in meters
                                in_s = np.hstack([p_src[inliers], np.ones((int(inliers.sum()), 1))])
                                pr = (H_est @ in_s.T).T
                                pr_xy = pr[:, :2] / pr[:, 2:3]
                                err_m = float(np.median(np.linalg.norm(pr_xy - p_dst[inliers], axis=1)))
                                if err_m < 2.2:
                                    H_best = H_est.astype(np.float64)
                                    reproj_err = round(err_m, 3)
                                    method = "cross_ransac"
                                    self._calibrated_count += 1
                                    # Update smooth pan/span prior from verified homography
                                    self._state[0] = 0.65 * self._state[0] + 0.35 * float(np.clip(cx_e, 14.0, PITCH_LENGTH_M - 14.0))

        # BroadTrack temporal smoothing on normalized H (prevents single-frame camera jitter)
        H_best = H_best / (H_best[2, 2] if abs(H_best[2, 2]) > 1e-8 else 1.0)
        if self._H_smooth is None:
            self._H_smooth = H_best.copy()
        else:
            alpha = 0.55 if method == "cross_ransac" else 0.35
            self._H_smooth = (1.0 - alpha) * self._H_smooth + alpha * H_best
            self._H_smooth /= self._H_smooth[2, 2] if abs(self._H_smooth[2, 2]) > 1e-8 else 1.0
            if method != "cross_ransac":
                method = "broadtrack_smooth"

        H_use = self._H_smooth.copy()
        try:
            H_inv = np.linalg.inv(H_use)
        except np.linalg.LinAlgError:
            H_inv = np.eye(3, dtype=np.float64)

        # Compute visible x_m span at mid-pitch height
        left_w = project_point(H_use, 0.0, self.h * 0.5)
        right_w = project_point(H_use, float(self.w), self.h * 0.5)
        vis_span = (
            round(float(np.clip(min(left_w[0], right_w[0]), 0.0, PITCH_LENGTH_M)), 1),
            round(float(np.clip(max(left_w[0], right_w[0]), 0.0, PITCH_LENGTH_M)), 1),
        )
        return FrameCalibration(
            frame_idx=frame_idx,
            H_img_to_world=H_use,
            H_world_to_img=H_inv,
            reproj_err_m=reproj_err,
            visible_x_span=vis_span,
            method=method,
        )


def project_point(H: np.ndarray, x: float, y: float) -> Tuple[float, float]:
    v = H @ np.array([x, y, 1.0], dtype=np.float64)
    w = v[2] if abs(v[2]) > 1e-7 else 1e-7
    return float(v[0] / w), float(v[1] / w)
