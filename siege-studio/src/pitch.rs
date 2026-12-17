use crate::runs::{OffBallRunRec, PassNetEdge, PassNetNode, TrackDot, TrackFrame, VodBox};
use slint::{Image, Rgba8Pixel, SharedPixelBuffer};

const PITCH_L: f32 = 105.0;
const PITCH_W: f32 = 68.0;

#[derive(Clone, Copy)]
struct Rgba(u8, u8, u8, u8);

#[derive(Clone)]
struct Canvas {
    w: usize,
    h: usize,
    buf: Vec<u8>,
}

impl Canvas {
    fn new(w: usize, h: usize, bg: Rgba) -> Self {
        let mut buf = vec![0u8; w * h * 4];
        for px in buf.chunks_exact_mut(4) {
            px[0] = bg.0;
            px[1] = bg.1;
            px[2] = bg.2;
            px[3] = bg.3;
        }
        Self { w, h, buf }
    }

    #[inline]
    fn blend(&mut self, x: i32, y: i32, c: Rgba) {
        if x < 0 || y < 0 || x >= self.w as i32 || y >= self.h as i32 || c.3 == 0 {
            return;
        }
        let idx = (y as usize * self.w + x as usize) * 4;
        if c.3 == 255 {
            self.buf[idx] = c.0;
            self.buf[idx + 1] = c.1;
            self.buf[idx + 2] = c.2;
            self.buf[idx + 3] = 255;
        } else {
            let a = c.3 as u32;
            let ia = 255 - a;
            self.buf[idx] = ((c.0 as u32 * a + self.buf[idx] as u32 * ia) / 255) as u8;
            self.buf[idx + 1] = ((c.1 as u32 * a + self.buf[idx + 1] as u32 * ia) / 255) as u8;
            self.buf[idx + 2] = ((c.2 as u32 * a + self.buf[idx + 2] as u32 * ia) / 255) as u8;
            self.buf[idx + 3] = 255;
        }
    }

    fn fill_rect(&mut self, x0: i32, y0: i32, rw: i32, rh: i32, c: Rgba) {
        let x1 = (x0 + rw).min(self.w as i32);
        let y1 = (y0 + rh).min(self.h as i32);
        for y in y0.max(0)..y1 {
            for x in x0.max(0)..x1 {
                self.blend(x, y, c);
            }
        }
    }

    fn stroke_rect(&mut self, x0: i32, y0: i32, rw: i32, rh: i32, c: Rgba) {
        self.line(x0 as f32, y0 as f32, (x0 + rw) as f32, y0 as f32, 1.0, c);
        self.line((x0 + rw) as f32, y0 as f32, (x0 + rw) as f32, (y0 + rh) as f32, 1.0, c);
        self.line((x0 + rw) as f32, (y0 + rh) as f32, x0 as f32, (y0 + rh) as f32, 1.0, c);
        self.line(x0 as f32, (y0 + rh) as f32, x0 as f32, y0 as f32, 1.0, c);
    }

    fn circle(&mut self, cx: f32, cy: f32, r: f32, fill: Rgba, border: Option<Rgba>) {
        let min_x = (cx - r - 2.0).floor() as i32;
        let max_x = (cx + r + 2.0).ceil() as i32;
        let min_y = (cy - r - 2.0).floor() as i32;
        let max_y = (cy + r + 2.0).ceil() as i32;
        for y in min_y..=max_y {
            for x in min_x..=max_x {
                let d = ((x as f32 - cx).powi(2) + (y as f32 - cy).powi(2)).sqrt();
                if d <= r - 0.8 {
                    self.blend(x, y, fill);
                } else if d <= r + 0.6 {
                    let bc = border.unwrap_or(fill);
                    let aa = ((r + 0.6 - d).clamp(0.0, 1.0) * bc.3 as f32) as u8;
                    self.blend(x, y, Rgba(bc.0, bc.1, bc.2, aa));
                }
            }
        }
    }

    fn circle_ring(&mut self, cx: f32, cy: f32, r: f32, c: Rgba) {
        let min_x = (cx - r - 2.0).floor() as i32;
        let max_x = (cx + r + 2.0).ceil() as i32;
        let min_y = (cy - r - 2.0).floor() as i32;
        let max_y = (cy + r + 2.0).ceil() as i32;
        for y in min_y..=max_y {
            for x in min_x..=max_x {
                let d = ((x as f32 - cx).powi(2) + (y as f32 - cy).powi(2)).sqrt();
                let diff = (d - r).abs();
                if diff < 1.1 {
                    let aa = ((1.1 - diff) * c.3 as f32) as u8;
                    self.blend(x, y, Rgba(c.0, c.1, c.2, aa));
                }
            }
        }
    }

    fn triangle(&mut self, cx: f32, cy: f32, r: f32, fill: Rgba, border: Rgba) {
        let p0 = (cx, cy - r * 1.15);
        let p1 = (cx - r * 1.05, cy + r * 0.90);
        let p2 = (cx + r * 1.05, cy + r * 0.90);
        let min_x = (cx - r - 2.0).floor() as i32;
        let max_x = (cx + r + 2.0).ceil() as i32;
        let min_y = (cy - r - 2.0).floor() as i32;
        let max_y = (cy + r + 2.0).ceil() as i32;
        let edge = |a: (f32, f32), b: (f32, f32), p: (f32, f32)| -> f32 {
            (p.0 - a.0) * (b.1 - a.1) - (p.1 - a.1) * (b.0 - a.0)
        };
        for y in min_y..=max_y {
            for x in min_x..=max_x {
                let p = (x as f32, y as f32);
                let e0 = edge(p0, p1, p);
                let e1 = edge(p1, p2, p);
                let e2 = edge(p2, p0, p);
                if (e0 <= 0.0 && e1 <= 0.0 && e2 <= 0.0) || (e0 >= 0.0 && e1 >= 0.0 && e2 >= 0.0) {
                    self.blend(x, y, fill);
                }
            }
        }
        self.line(p0.0, p0.1, p1.0, p1.1, 1.3, border);
        self.line(p1.0, p1.1, p2.0, p2.1, 1.3, border);
        self.line(p2.0, p2.1, p0.0, p0.1, 1.3, border);
    }

    fn line(&mut self, x0: f32, y0: f32, x1: f32, y1: f32, thick: f32, c: Rgba) {
        let dx = x1 - x0;
        let dy = y1 - y0;
        let steps = dx.abs().max(dy.abs()).ceil().max(1.0) as i32;
        let rad = (thick * 0.5).max(0.5);
        for i in 0..=steps {
            let t = i as f32 / steps as f32;
            let px = x0 + dx * t;
            let py = y0 + dy * t;
            if rad <= 0.7 {
                self.blend(px.round() as i32, py.round() as i32, c);
            } else {
                let r_i = rad.ceil() as i32;
                for oy in -r_i..=r_i {
                    for ox in -r_i..=r_i {
                        if (ox * ox + oy * oy) as f32 <= rad * rad + 0.3 {
                            self.blend(px.round() as i32 + ox, py.round() as i32 + oy, c);
                        }
                    }
                }
            }
        }
    }

    fn dashed_line(&mut self, x0: f32, y0: f32, x1: f32, y1: f32, thick: f32, dash: f32, gap: f32, c: Rgba) {
        let len = ((x1 - x0).powi(2) + (y1 - y0).powi(2)).sqrt();
        if len < 1.0 {
            return;
        }
        let ux = (x1 - x0) / len;
        let uy = (y1 - y0) / len;
        let mut d = 0.0;
        while d < len {
            let d_end = (d + dash).min(len);
            self.line(x0 + ux * d, y0 + uy * d, x0 + ux * d_end, y0 + uy * d_end, thick, c);
            d += dash + gap;
        }
    }

    fn fill_polygon(&mut self, pts: &[(f32, f32)], fill: Rgba) {
        if pts.len() < 3 {
            return;
        }
        let min_y = pts.iter().map(|p| p.1).fold(f32::INFINITY, f32::min).floor().max(0.0) as i32;
        let max_y = pts.iter().map(|p| p.1).fold(f32::NEG_INFINITY, f32::max).ceil().min(self.h as f32 - 1.0) as i32;
        let mut nodes = Vec::with_capacity(pts.len());
        for y in min_y..=max_y {
            nodes.clear();
            let fy = y as f32 + 0.5;
            let mut j = pts.len() - 1;
            for i in 0..pts.len() {
                let (xi, yi) = pts[i];
                let (xj, yj) = pts[j];
                if (yi < fy && yj >= fy) || (yj < fy && yi >= fy) {
                    let x = xi + (fy - yi) / (yj - yi) * (xj - xi);
                    nodes.push(x);
                }
                j = i;
            }
            nodes.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
            for pair in nodes.chunks_exact(2) {
                let x0 = pair[0].ceil().max(0.0) as i32;
                let x1 = pair[1].floor().min(self.w as f32 - 1.0) as i32;
                for x in x0..=x1 {
                    self.blend(x, y, fill);
                }
            }
        }
    }

    fn to_slint_image(&self) -> Image {
        let mut spb = SharedPixelBuffer::<Rgba8Pixel>::new(self.w as u32, self.h as u32);
        let dst = spb.make_mut_bytes();
        dst.copy_from_slice(&self.buf);
        Image::from_rgba8(spb)
    }
}

fn stroke_pitch_markings(cv: &mut Canvas, pad: i32) -> (f32, f32, f32, f32) {
    let pw = (cv.w as i32 - pad * 2) as f32;
    let ph = (cv.h as i32 - pad * 2) as f32;
    let x0 = pad as f32;
    let y0 = pad as f32;

    let line = Rgba(235, 240, 238, 72);
    cv.stroke_rect(pad, pad, pw as i32, ph as i32, line);
    // Halfway line + center circle
    let cx = x0 + pw * 0.5;
    let cy = y0 + ph * 0.5;
    cv.line(cx, y0, cx, y0 + ph, 1.0, line);
    cv.circle_ring(cx, cy, ph * (9.15 / PITCH_W), line);
    cv.circle(cx, cy, 2.0, line, None);

    // Penalty & 6-yard boxes
    let pen_w = pw * (16.5 / PITCH_L);
    let pen_h = ph * (40.3 / PITCH_W);
    let six_w = pw * (5.5 / PITCH_L);
    let six_h = ph * (18.3 / PITCH_W);
    cv.stroke_rect(x0 as i32, (cy - pen_h * 0.5) as i32, pen_w as i32, pen_h as i32, line);
    cv.stroke_rect((x0 + pw - pen_w) as i32, (cy - pen_h * 0.5) as i32, pen_w as i32, pen_h as i32, line);
    cv.stroke_rect(x0 as i32, (cy - six_h * 0.5) as i32, six_w as i32, six_h as i32, line);
    cv.stroke_rect((x0 + pw - six_w) as i32, (cy - six_h * 0.5) as i32, six_w as i32, six_h as i32, line);

    (x0, y0, pw, ph)
}

fn draw_pitch_lines(cv: &mut Canvas, pad: i32) -> (f32, f32, f32, f32) {
    let pw = (cv.w as i32 - pad * 2) as f32;
    let ph = (cv.h as i32 - pad * 2) as f32;
    let x0 = pad as f32;
    let y0 = pad as f32;

    // Subtle Apple-crafted dark architectural pitch striping (zero neon!)
    let stripes = 10;
    let sw = pw / stripes as f32;
    for i in 0..stripes {
        let c = if i % 2 == 0 { Rgba(18, 28, 22, 255) } else { Rgba(21, 32, 25, 255) };
        cv.fill_rect((x0 + i as f32 * sw) as i32, y0 as i32, sw.ceil() as i32, ph as i32, c);
    }

    stroke_pitch_markings(cv, pad)
}

fn convex_hull(mut pts: Vec<(f32, f32)>) -> Vec<(f32, f32)> {
    if pts.len() < 3 {
        return pts;
    }
    pts.sort_by(|a, b| {
        a.0.partial_cmp(&b.0)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal))
    });
    let cross = |o: (f32, f32), a: (f32, f32), b: (f32, f32)| -> f32 {
        (a.0 - o.0) * (b.1 - o.1) - (a.1 - o.1) * (b.0 - o.0)
    };
    let mut lower = vec![];
    for &p in &pts {
        while lower.len() >= 2 && cross(lower[lower.len() - 2], lower[lower.len() - 1], p) <= 0.0 {
            lower.pop();
        }
        lower.push(p);
    }
    let mut upper = vec![];
    for &p in pts.iter().rev() {
        while upper.len() >= 2 && cross(upper[upper.len() - 2], upper[upper.len() - 1], p) <= 0.0 {
            upper.pop();
        }
        upper.push(p);
    }
    lower.pop();
    upper.pop();
    lower.extend(upper);
    lower
}

#[derive(Clone, Copy)]
pub struct Arrow {
    pub x0: f32,
    pub y0: f32,
    pub x1: f32,
    pub y1: f32,
}

/// Render 60fps 2D Tactical Radar directly into a Slint Image (Blue Siege, Red Opponent, Dark GKs,
/// constant Back-3 line, optional Pitch Control surface, Passing Network, Off-Ball Run arrows, Compactness Hull & Telestrator).
pub fn render_radar_frame(
    frame: Option<&TrackFrame>,
    ball: crate::playback::BallSample,
    playback: Option<&crate::playback::Layer>,
    ball_trail: &[(f32, f32)],
    arrows: &[Arrow],
    show_hull: bool,
    show_backline: bool,
    pitch_ctrl: Option<&[Vec<u8>]>,
    pass_net: Option<(&[PassNetNode], &[PassNetEdge])>,
    active_runs: &[&OffBallRunRec],
    width: usize,
    height: usize,
) -> (Image, String) {
    thread_local!{
        static BASE:std::cell::RefCell<Option<(Canvas,(f32,f32,f32,f32))>>=const{std::cell::RefCell::new(None)};
    }
    let (mut cv,(x0,y0,pw,ph))=BASE.with(|cell|{
        let mut cached=cell.borrow_mut();
        if !cached.as_ref().is_some_and(|(c,_)|c.w==width && c.h==height){
            let mut cv=Canvas::new(width,height,Rgba(13,14,16,255));
            let dims=draw_pitch_lines(&mut cv,16);
            *cached=Some((cv,dims));
        }
        cached.as_ref().unwrap().clone()
    });
    let to_px = |mx: f32, my: f32| -> (f32, f32) {
        (
            x0 + (mx / PITCH_L).clamp(0.0, 1.0) * pw,
            y0 + (my / PITCH_W).clamp(0.0, 1.0) * ph,
        )
    };

    // 0. Optional Spearman Pitch Control Surface (21x14 spatial dominance grid: Blue Home vs Red Away)
    if let Some(grid) = pitch_ctrl {
        if grid.len() == 14 && !grid[0].is_empty() && grid.iter().all(|row|row.len()==grid[0].len()) {
            let cols = grid[0].len();
            let cw = pw / cols as f32;
            let ch = ph / 14.0;
            for gy in 0..14 {
                for gx in 0..cols {
                    let p_home = grid[gy][gx] as f32 / 100.0;
                    let strength = ((p_home - 0.5).abs() * 2.0).clamp(0.0, 1.0);
                    if strength < 0.08 {
                        continue;
                    }
                    let alpha = (strength * 78.0) as u8;
                    let col = if p_home >= 0.5 {
                        Rgba(59, 130, 246, alpha)
                    } else {
                        Rgba(229, 72, 77, alpha)
                    };
                    let rx = (x0 + gx as f32 * cw) as i32;
                    let ry = (y0 + gy as f32 * ch) as i32;
                    cv.fill_rect(rx, ry, cw.ceil() as i32 + 1, ch.ceil() as i32 + 1, col);
                }
            }
        }
    }

    // 0B. Optional Passing Network Overlay (edges weighted by volume & xT + hub rings)
    if let Some((nodes, edges)) = pass_net {
        for e in edges {
            let p1 = to_px(e.from_xy.0, e.from_xy.1);
            let p2 = to_px(e.to_xy.0, e.to_xy.1);
            let thick = (1.2 + (e.count as f32) * 0.65).clamp(1.2, 4.8);
            let col = if e.xt > 0.02 {
                Rgba(40, 205, 106, 175)
            } else {
                Rgba(148, 163, 184, 135)
            };
            cv.line(p1.0, p1.1, p2.0, p2.1, thick, col);
        }
        for n in nodes {
            let (px, py) = to_px(n.x_m, n.y_m);
            let rad = (5.0 + (n.touches as f32).sqrt() * 2.2).clamp(5.0, 13.0);
            cv.circle(px, py, rad, Rgba(59, 130, 246, 55), Some(Rgba(147, 197, 253, 180)));
        }
    }

    // 0C. Active SkillCorner Off-Ball Run Arrows (within +-1.5s of current timestamp)
    for r in active_runs {
        let p0 = to_px(r.start_xy.0, r.start_xy.1);
        let p1 = to_px(r.end_xy.0, r.end_xy.1);
        let rc = if r.targeted {
            Rgba(40, 205, 106, 225)
        } else if r.team == "HOME" {
            Rgba(56, 189, 248, 210)
        } else {
            Rgba(251, 146, 60, 200)
        };
        cv.dashed_line(p0.0, p0.1, p1.0, p1.1, 2.0, 5.0, 3.0, rc);
        let ang = (p1.1 - p0.1).atan2(p1.0 - p0.0);
        cv.line(p1.0, p1.1, p1.0 - 8.0 * (ang - 0.5).cos(), p1.1 - 8.0 * (ang - 0.5).sin(), 2.0, rc);
        cv.line(p1.0, p1.1, p1.0 - 8.0 * (ang + 0.5).cos(), p1.1 - 8.0 * (ang + 0.5).sin(), 2.0, rc);
    }

    let mut hull_label = String::new();

    if let Some(fr) = frame {
        // 1. Optional Compactness Convex Hull (Home outfield)
        if show_hull {
            let outfield: Vec<(f32, f32)> = fr
                .home
                .iter()
                .filter(|d| !d.is_gk)
                .map(|d| (d.x, d.y))
                .collect();
            if outfield.len() >= 3 {
                let min_x = outfield.iter().map(|p| p.0).fold(f32::INFINITY, f32::min);
                let max_x = outfield.iter().map(|p| p.0).fold(f32::NEG_INFINITY, f32::max);
                let min_y = outfield.iter().map(|p| p.1).fold(f32::INFINITY, f32::min);
                let max_y = outfield.iter().map(|p| p.1).fold(f32::NEG_INFINITY, f32::max);
                hull_label = format!("{:.1}m L × {:.1}m W", max_x - min_x, max_y - min_y);
                let hull_m = convex_hull(outfield);
                let hull_px: Vec<(f32, f32)> = hull_m.iter().map(|&(x, y)| to_px(x, y)).collect();
                cv.fill_polygon(&hull_px, Rgba(59, 130, 246, 32));
                for i in 0..hull_px.len() {
                    let a = hull_px[i];
                    let b = hull_px[(i + 1) % hull_px.len()];
                    cv.line(a.0, a.1, b.0, b.1, 1.4, Rgba(96, 165, 250, 150));
                }
            }
        }

        // 2. Constant Back-3 Line (never cuts out — sorts deepest 3 outfield Siege defenders!)
        if show_backline {
            let mut defs: Vec<&TrackDot> = fr.home.iter().filter(|d| !d.is_gk).collect();
            defs.sort_by(|a, b| a.x.partial_cmp(&b.x).unwrap_or(std::cmp::Ordering::Equal));
            if defs.len() >= 3 {
                let mut b3: Vec<(f32, f32)> = defs[0..3].iter().map(|d| (d.x, d.y)).collect();
                b3.sort_by(|a, b| a.1.partial_cmp(&b.1).unwrap_or(std::cmp::Ordering::Equal));
                let p0 = to_px(b3[0].0, b3[0].1);
                let p1 = to_px(b3[1].0, b3[1].1);
                let p2 = to_px(b3[2].0, b3[2].1);
                let line_c = Rgba(147, 197, 253, 195);
                cv.dashed_line(p0.0, p0.1, p1.0, p1.1, 1.8, 6.0, 4.0, line_c);
                cv.dashed_line(p1.0, p1.1, p2.0, p2.1, 1.8, 6.0, 4.0, line_c);
            }
        }

        // 3. Ball trail
        if ball_trail.len() >= 2 {
            for i in 1..ball_trail.len() {
                let a = to_px(ball_trail[i - 1].0, ball_trail[i - 1].1);
                let b = to_px(ball_trail[i].0, ball_trail[i].1);
                let alpha = (30 + (i * 180 / ball_trail.len())) as u8;
                cv.line(a.0, a.1, b.0, b.1, 1.5, Rgba(245, 200, 75, alpha));
            }
        }

        let mut player = |home:bool,x:f32,y:f32,gk:bool,opacity:f32,estimate:bool| {
            let (px,py)=to_px(x,y);
            let tint=|r,g,b| Rgba(r,g,b,(255.*opacity) as u8);
            if home {
                let fill=if gk {tint(23,52,128)} else {tint(59,130,246)};
                cv.triangle(px,py,if gk {7.6} else {6.8},fill,tint(239,246,255));
            } else {
                let fill=if gk {tint(127,29,29)} else {tint(229,72,77)};
                cv.circle(px,py,if gk {7.2} else {6.2},fill,Some(tint(255,240,240)));
            }
            if gk {cv.circle(px,py,2.1,tint(245,245,245),None);}
            if estimate {cv.circle(px,py,2.0,tint(18,23,32),None);}
        };
        if let Some(layer)=playback {
            for s in [1,0] {
                for p in &layer[s] {player(s==0,p.x,p.y,p.keeper,p.opacity,p.estimate);}
            }
        } else {
            for d in &fr.away {player(false,d.x,d.y,d.is_gk,1.,false);}
            for d in &fr.home {player(true,d.x,d.y,d.is_gk,1.,false);}
        }

        // 6. Ball
        if let Some((bx, by)) = ball.point {
            let (px, py) = to_px(bx, by);
            if ball.estimated {
                cv.circle(px, py, 6.5, Rgba(20, 20, 20, 180), Some(Rgba(250, 204, 21, 220)));
            }
            cv.circle(px, py, 4.4, Rgba(250, 204, 21, 255), Some(Rgba(20, 20, 20, 255)));
        }
    }

    // 7. Interactive Telestrator Arrows (normalized 0..1 coordinates)
    for ar in arrows {
        let ax0 = ar.x0 * width as f32;
        let ay0 = ar.y0 * height as f32;
        let ax1 = ar.x1 * width as f32;
        let ay1 = ar.y1 * height as f32;
        let ac = Rgba(245, 184, 46, 235);
        cv.line(ax0, ay0, ax1, ay1, 2.5, ac);
        let ang = (ay1 - ay0).atan2(ax1 - ax0);
        let hl = 10.0;
        cv.line(ax1, ay1, ax1 - hl * (ang - 0.45).cos(), ay1 - hl * (ang - 0.45).sin(), 2.4, ac);
        cv.line(ax1, ay1, ax1 - hl * (ang + 0.45).cos(), ay1 - hl * (ang + 0.45).sin(), 2.4, ac);
    }

    (cv.to_slint_image(), hull_label)
}

/// Render crisp Apple-crafted 0-99 Positional Percentile Spider Radar directly to a Slint Image.
pub fn render_spider_radar(percentiles: &[(String, i32)], size: usize) -> Image {
    let mut cv = Canvas::new(size, size, Rgba(20, 22, 25, 255));
    let n = percentiles.len();
    if n < 3 {
        return cv.to_slint_image();
    }
    let cx = size as f32 * 0.5;
    let cy = size as f32 * 0.5;
    let max_r = size as f32 * 0.41;

    // Concentric rings (25, 50, 75, 100)
    for step in [0.25_f32, 0.50, 0.75, 1.0] {
        let r = max_r * step;
        let pts: Vec<(f32, f32)> = (0..n)
            .map(|i| {
                let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
                (cx + ang.cos() * r, cy + ang.sin() * r)
            })
            .collect();
        for i in 0..n {
            let a = pts[i];
            let b = pts[(i + 1) % n];
            let gc = if step > 0.95 { Rgba(70, 76, 88, 160) } else { Rgba(55, 60, 70, 110) };
            cv.line(a.0, a.1, b.0, b.1, 1.0, gc);
        }
    }

    // Spokes
    for i in 0..n {
        let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
        cv.line(cx, cy, cx + ang.cos() * max_r, cy + ang.sin() * max_r, 1.0, Rgba(55, 60, 70, 120));
    }

    // Player polygon
    let poly: Vec<(f32, f32)> = percentiles
        .iter()
        .enumerate()
        .map(|(i, (_, pct))| {
            let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
            let r = max_r * ((*pct).clamp(6, 99) as f32 / 100.0);
            (cx + ang.cos() * r, cy + ang.sin() * r)
        })
        .collect();

    cv.fill_polygon(&poly, Rgba(40, 205, 106, 56));
    for i in 0..n {
        let a = poly[i];
        let b = poly[(i + 1) % n];
        cv.line(a.0, a.1, b.0, b.1, 2.0, Rgba(40, 205, 106, 235));
    }
    for &(px, py) in &poly {
        cv.circle(px, py, 3.2, Rgba(245, 245, 247, 255), Some(Rgba(40, 205, 106, 255)));
    }
    cv.to_slint_image()
}

/// Render 21x14 player pitch heatmap cleanly into a Slint Image.
pub fn render_heatmap(heat: &[Vec<f64>], w: usize, h: usize) -> Image {
    let mut cv = Canvas::new(w, h, Rgba(15, 22, 18, 255));
    let (x0, y0, pw, ph) = draw_pitch_lines(&mut cv, 10);
    if heat.len() == 14 && heat[0].len() == 21 {
        // Collect all non-zero grid cells (center coordinates in grid space) for true 2D Gaussian KDE.
        let mut pts: Vec<(f32, f32, f32)> = Vec::new();
        for gy in 0..14 {
            for gx in 0..21 {
                let v = heat[gy][gx] as f32;
                if v > 0.0 {
                    pts.push((gx as f32 + 0.5, gy as f32 + 0.5, v));
                }
            }
        }
        if !pts.is_empty() {
            // Adaptive bandwidth: slightly wider when sparse so isolated actions blend naturally.
            let total_mass: f32 = pts.iter().map(|p| p.2).sum();
            let sigma: f32 = if total_mass < 25.0 { 1.45 } else if total_mass < 80.0 { 1.25 } else { 1.10 };
            let inv_2s2 = 1.0 / (2.0 * sigma * sigma);
            let cut_r2 = (sigma * 3.1) * (sigma * 3.1);

            let x_lo = (x0.floor() as usize).min(w);
            let x_hi = ((x0 + pw).ceil() as usize).min(w);
            let y_lo = (y0.floor() as usize).min(h);
            let y_hi = ((y0 + ph).ceil() as usize).min(h);
            let rw = x_hi.saturating_sub(x_lo);
            let rh = y_hi.saturating_sub(y_lo);
            let mut field = vec![0.0_f32; rw * rh];
            let mut mx = 0.0_f32;

            for iy in 0..rh {
                let fy = ((y_lo + iy) as f32 - y0) / ph * 14.0;
                for ix in 0..rw {
                    let fx = ((x_lo + ix) as f32 - x0) / pw * 21.0;
                    let mut acc = 0.0_f32;
                    for &(gx, gy, wt) in &pts {
                        let dx = fx - gx;
                        let dy = fy - gy;
                        let d2 = dx * dx + dy * dy;
                        if d2 < cut_r2 {
                            acc += wt * (-d2 * inv_2s2).exp();
                        }
                    }
                    field[iy * rw + ix] = acc;
                    if acc > mx {
                        mx = acc;
                    }
                }
            }

            if mx > 0.0 {
                // Soft log compression keeps secondary zones visible instead of letting 1 hotspot wash out the pitch.
                let log_den = (1.0_f32 + 4.5).ln();
                for iy in 0..rh {
                    let py = (y_lo + iy) as i32;
                    for ix in 0..rw {
                        let raw = field[iy * rw + ix] / mx;
                        if raw < 0.035 {
                            continue;
                        }
                        let t = ((1.0 + 4.5 * raw).ln() / log_den).clamp(0.0, 1.0);
                        // Smooth FM/Opta thermal gradient: deep emerald -> lime -> warm gold -> orange-red -> crimson
                        let (r, g, b) = if t < 0.30 {
                            let k = t / 0.30;
                            ((20.0 + 42.0 * k) as u8, (148.0 + 74.0 * k) as u8, (108.0 - 18.0 * k) as u8)
                        } else if t < 0.60 {
                            let k = (t - 0.30) / 0.30;
                            ((62.0 + 186.0 * k) as u8, (222.0 - 22.0 * k) as u8, (90.0 - 62.0 * k) as u8)
                        } else if t < 0.85 {
                            let k = (t - 0.60) / 0.25;
                            ((248.0 + 4.0 * k) as u8, (200.0 - 115.0 * k) as u8, (28.0 + 8.0 * k) as u8)
                        } else {
                            let k = (t - 0.85) / 0.15;
                            ((252.0 - 16.0 * k) as u8, (85.0 - 47.0 * k) as u8, (36.0 + 10.0 * k) as u8)
                        };
                        let alpha = (((raw - 0.035) / 0.965).clamp(0.0, 1.0).powf(0.85) * 205.0) as u8;
                        cv.blend((x_lo + ix) as i32, py, Rgba(r, g, b, alpha));
                    }
                }
                // Re-stroke pitch markings only (no opaque grass fill!) so lines stay crisp above heat
                stroke_pitch_markings(&mut cv, 10);
            }
        }
    }
    // Attacking direction arrow (left -> right) along the bottom margin
    let ay = (h as f32) - 5.0;
    let ax1 = x0 + pw * 0.36;
    let ax2 = x0 + pw * 0.64;
    let col = Rgba(120, 175, 145, 165);
    cv.line(ax1, ay, ax2, ay, 1.2, col);
    cv.line(ax2 - 4.0, ay - 2.5, ax2, ay, 1.2, col);
    cv.line(ax2 - 4.0, ay + 2.5, ax2, ay, 1.2, col);
    cv.to_slint_image()
}

/// Decode raw PNG/JPEG/WebP bytes (VPG avatar, club logo, or country flag) into a crisp Slint Image!
pub fn decode_image_bytes(bytes: &[u8], max_dim: u32) -> Option<Image> {
    let img = image::load_from_memory(bytes).ok()?;
    let resized = if img.width() > max_dim || img.height() > max_dim {
        img.resize(max_dim, max_dim, image::imageops::FilterType::Lanczos3)
    } else {
        img
    };
    let rgba = resized.to_rgba8();
    let (w, h) = rgba.dimensions();
    let mut spb = SharedPixelBuffer::<Rgba8Pixel>::new(w, h);
    spb.make_mut_bytes().copy_from_slice(rgba.as_raw());
    Some(Image::from_rgba8(spb))
}

/// Minimal sharp monochrome placeholder image when a player has no VPG avatar yet.
pub fn empty_avatar(size: usize) -> Image {
    let mut cv = Canvas::new(size, size, Rgba(28, 30, 34, 255));
    let cx = size as f32 * 0.5;
    cv.circle(cx, size as f32 * 0.36, size as f32 * 0.16, Rgba(74, 80, 92, 255), None);
    cv.circle(cx, size as f32 * 0.86, size as f32 * 0.30, Rgba(74, 80, 92, 255), None);
    cv.to_slint_image()
}

/// Crisp Apple-style vertical football pitch canvas for the interactive Squad Planner lineup.
pub fn render_vertical_pitch(w: usize, h: usize) -> Image {
    let mut cv = Canvas::new(w, h, Rgba(15, 17, 20, 255));
    let pad = 16;
    let pw = (w as i32 - pad * 2) as f32;
    let ph = (h as i32 - pad * 2) as f32;
    let x0 = pad as f32;
    let y0 = pad as f32;

    let stripes = 10;
    let sh = ph / stripes as f32;
    for i in 0..stripes {
        let c = if i % 2 == 0 { Rgba(17, 26, 20, 255) } else { Rgba(20, 30, 23, 255) };
        cv.fill_rect(x0 as i32, (y0 + i as f32 * sh) as i32, pw as i32, sh.ceil() as i32, c);
    }

    let line = Rgba(235, 240, 238, 52);
    cv.stroke_rect(pad, pad, pw as i32, ph as i32, line);
    let cx = x0 + pw * 0.5;
    let cy = y0 + ph * 0.5;
    cv.line(x0, cy, x0 + pw, cy, 1.0, line);
    cv.circle_ring(cx, cy, pw * (9.15 / PITCH_W), line);
    cv.circle(cx, cy, 2.0, line, None);

    let pen_w = pw * (40.3 / PITCH_W);
    let pen_h = ph * (16.5 / PITCH_L);
    let six_w = pw * (18.3 / PITCH_W);
    let six_h = ph * (5.5 / PITCH_L);
    cv.stroke_rect((cx - pen_w * 0.5) as i32, y0 as i32, pen_w as i32, pen_h as i32, line);
    cv.stroke_rect((cx - pen_w * 0.5) as i32, (y0 + ph - pen_h) as i32, pen_w as i32, pen_h as i32, line);
    cv.stroke_rect((cx - six_w * 0.5) as i32, y0 as i32, six_w as i32, six_h as i32, line);
    cv.stroke_rect((cx - six_w * 0.5) as i32, (y0 + ph - six_h) as i32, six_w as i32, six_h as i32, line);
    cv.to_slint_image()
}

/// Pure geometric point-in-polygon check for a sharp 5-point star centered at `(cx, cy)`.
fn point_in_star(px: f32, py: f32, cx: f32, cy: f32, r_outer: f32, r_inner: f32) -> bool {
    let mut verts = [(0.0_f32, 0.0_f32); 10];
    for i in 0..10 {
        let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * (std::f32::consts::TAU / 10.0);
        let r = if i % 2 == 0 { r_outer } else { r_inner };
        verts[i] = (cx + ang.cos() * r, cy + ang.sin() * r);
    }
    let mut inside = false;
    let mut j = 9usize;
    for i in 0..10 {
        let (xi, yi) = verts[i];
        let (xj, yj) = verts[j];
        if ((yi > py) != (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi) + xi) {
            inside = !inside;
        }
        j = i;
    }
    inside
}

/// Render 5 razor-sharp, 3x supersampled geometric vector stars (with true half-filled stars — ZERO emojis or fractions!).
pub fn render_star_rating(rating: f64) -> Image {
    // The renderer quantizes to eleven possible images. Keep them on the
    // UI thread so refreshing a list does not rasterize hundreds of copies.
    thread_local! {
        static STARS: std::cell::RefCell<[Option<Image>;11]>=std::cell::RefCell::new(std::array::from_fn(|_|None));
    }
    let key=(rating.clamp(0.,5.)*2.).round() as usize;
    STARS.with(|cache|cache.borrow_mut()[key].get_or_insert_with(||paint_stars(key as i32)).clone())
}

fn paint_stars(halves:i32) -> Image {
    let w = 120usize;
    let h = 22usize;
    let mut buf = vec![0u8; w * h * 4];

    let full_c = (229u8, 169u8, 59u8);   // Crisp Apple amber-gold #E5A93B
    let empty_c = (46u8, 50u8, 60u8);    // Muted graphite #2E323C
    let r_outer = 9.0_f32;
    let r_inner = 3.7_f32;
    let cy = h as f32 * 0.5 + 0.4;
    let step = 22.0_f32;
    let start_x = 16.0_f32;


    for y in 0..h {
        for x in 0..w {
            let mut r_acc = 0u32;
            let mut g_acc = 0u32;
            let mut b_acc = 0u32;
            let mut a_acc = 0u32;
            // 3x3 supersampling for razor-sharp anti-aliased edges
            for sy in 0..3 {
                for sx in 0..3 {
                    let fx = x as f32 + (sx as f32 + 0.5) / 3.0;
                    let fy = y as f32 + (sy as f32 + 0.5) / 3.0;
                    // Check nearest star slot
                    let s_idx = ((fx - start_x) / step).round().clamp(0.0, 4.0) as i32;
                    let scx = start_x + s_idx as f32 * step;
                    if point_in_star(fx, fy, scx, cy, r_outer, r_inner) {
                        let star_halves = (halves - s_idx * 2).clamp(0, 2);
                        let filled = star_halves == 2 || (star_halves == 1 && fx <= scx);
                        let col = if filled { full_c } else { empty_c };
                        r_acc += col.0 as u32;
                        g_acc += col.1 as u32;
                        b_acc += col.2 as u32;
                        a_acc += 255;
                    }
                }
            }
            if a_acc > 0 {
                let idx = (y * w + x) * 4;
                let samples = a_acc / 255;
                buf[idx] = (r_acc / samples) as u8;
                buf[idx + 1] = (g_acc / samples) as u8;
                buf[idx + 2] = (b_acc / samples) as u8;
                buf[idx + 3] = (a_acc / 9) as u8;
            }
        }
    }
    let mut spb = SharedPixelBuffer::<Rgba8Pixel>::new(w as u32, h as u32);
    spb.make_mut_bytes().copy_from_slice(&buf);
    Image::from_rgba8(spb)
}

/// Render an actual VOD JPEG frame (`640x360`) with a togglable live player tracking & recognition overlay
/// (sharp Apple corner brackets, Blue Siege / Red Opponent foot rings, and live recognized HUD indicators!).
pub fn render_vod_frame_with_overlay(
    jpg_bytes: &[u8],
    boxes: &[VodBox],
    show_overlay: bool,
) -> Option<Image> {
    let img = image::load_from_memory(jpg_bytes).ok()?.to_rgba8();
    let (w, h) = (img.width() as usize, img.height() as usize);
    let mut cv = Canvas {
        w,
        h,
        buf: img.into_raw(),
    };

    if show_overlay {
        for b in boxes {
            let x1 = (b.x1 * w as f32).clamp(0.0, w as f32 - 2.0);
            let y1 = (b.y1 * h as f32).clamp(0.0, h as f32 - 2.0);
            let x2 = (b.x2 * w as f32).clamp(x1 + 4.0, w as f32 - 1.0);
            let y2 = (b.y2 * h as f32).clamp(y1 + 4.0, h as f32 - 1.0);
            if b.team == 2 {
                // Dedicated gold ball reticle
                let cx = (x1 + x2) * 0.5;
                let cy = (y1 + y2) * 0.5;
                cv.circle(cx, cy, 6.5, Rgba(250, 204, 21, 55), Some(Rgba(250, 204, 21, 245)));
                continue;
            }
            let bw = x2 - x1;
            let bh = y2 - y1;
            let col = if b.team == 0 {
                Rgba(59, 130, 246, 235) // Siege Blue
            } else {
                Rgba(229, 72, 77, 235)  // Opponent Red
            };
            let fill = if b.team == 0 {
                Rgba(59, 130, 246, 28)
            } else {
                Rgba(229, 72, 77, 28)
            };
            cv.fill_rect(x1 as i32, y1 as i32, bw as i32, bh as i32, fill);
            let cl = (bw.min(bh) * 0.28).clamp(4.0, 10.0);
            cv.line(x1, y1, x1 + cl, y1, 1.8, col);
            cv.line(x1, y1, x1, y1 + cl, 1.8, col);
            cv.line(x2, y1, x2 - cl, y1, 1.8, col);
            cv.line(x2, y1, x2, y1 + cl, 1.8, col);
            cv.line(x1, y2, x1 + cl, y2, 1.8, col);
            cv.line(x1, y2, x1, y2 - cl, 1.8, col);
            cv.line(x2, y2, x2 - cl, y2, 1.8, col);
            cv.line(x2, y2, x2, y2 - cl, 1.8, col);
            let fx = (x1 + x2) * 0.5;
            cv.line(fx - 5.0, y2 + 2.0, fx + 5.0, y2 + 2.0, 2.0, col);
        }
    }

    Some(cv.to_slint_image())
}

/// Overlapping Dual-Polygon 0-99 Positional Percentile Spider Radar for Side-by-Side 2-Player Comparison.
/// Player A = Emerald (#28CD6A), Player B = Blue (#3B82F6).
pub fn render_dual_spider_radar(
    pcts_a: &[(String, i32)],
    pcts_b: &[(String, i32)],
    size: usize,
) -> Image {
    let mut cv = Canvas::new(size, size, Rgba(20, 22, 25, 255));
    let n = pcts_a.len().min(pcts_b.len());
    if n < 3 {
        return cv.to_slint_image();
    }
    let cx = size as f32 * 0.5;
    let cy = size as f32 * 0.5;
    let max_r = size as f32 * 0.42;

    for step in [0.25_f32, 0.50, 0.75, 1.0] {
        let r = max_r * step;
        let pts: Vec<(f32, f32)> = (0..n)
            .map(|i| {
                let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
                (cx + ang.cos() * r, cy + ang.sin() * r)
            })
            .collect();
        for i in 0..n {
            let a = pts[i];
            let b = pts[(i + 1) % n];
            let gc = if step > 0.95 { Rgba(74, 80, 94, 170) } else { Rgba(55, 60, 70, 110) };
            cv.line(a.0, a.1, b.0, b.1, 1.0, gc);
        }
    }
    for i in 0..n {
        let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
        cv.line(cx, cy, cx + ang.cos() * max_r, cy + ang.sin() * max_r, 1.0, Rgba(55, 60, 70, 120));
    }

    let make_poly = |pcts: &[(String, i32)]| -> Vec<(f32, f32)> {
        (0..n)
            .map(|i| {
                let ang = -std::f32::consts::FRAC_PI_2 + i as f32 * std::f32::consts::TAU / n as f32;
                let r = max_r * (pcts[i].1.clamp(6, 99) as f32 / 100.0);
                (cx + ang.cos() * r, cy + ang.sin() * r)
            })
            .collect()
    };

    // Player B (Blue) underneath
    let poly_b = make_poly(pcts_b);
    cv.fill_polygon(&poly_b, Rgba(59, 130, 246, 52));
    for i in 0..n {
        let a = poly_b[i];
        let b = poly_b[(i + 1) % n];
        cv.line(a.0, a.1, b.0, b.1, 2.0, Rgba(59, 130, 246, 235));
    }
    for &(px, py) in &poly_b {
        cv.circle(px, py, 3.0, Rgba(245, 245, 247, 255), Some(Rgba(59, 130, 246, 255)));
    }

    // Player A (Emerald) on top
    let poly_a = make_poly(pcts_a);
    cv.fill_polygon(&poly_a, Rgba(40, 205, 106, 52));
    for i in 0..n {
        let a = poly_a[i];
        let b = poly_a[(i + 1) % n];
        cv.line(a.0, a.1, b.0, b.1, 2.0, Rgba(40, 205, 106, 235));
    }
    for &(px, py) in &poly_a {
        cv.circle(px, py, 3.0, Rgba(245, 245, 247, 255), Some(Rgba(40, 205, 106, 255)));
    }

    cv.to_slint_image()
}

/// Crisp tiny geometric trophy cup / medal icon fallback (22x22) for VPG player honours.
pub fn render_trophy_icon(is_trophy: bool, size: usize) -> Image {
    let mut cv = Canvas::new(size, size, Rgba(0, 0, 0, 0));
    let s = size as f32;
    let gold = Rgba(229, 169, 59, 255);
    let gold_hi = Rgba(248, 212, 122, 255);
    let ribbon = Rgba(59, 130, 246, 255);
    if is_trophy {
        // Classic crisp geometric cup silhouette
        cv.fill_rect((s * 0.24) as i32, (s * 0.14) as i32, (s * 0.52) as i32, (s * 0.36) as i32, gold);
        cv.fill_rect((s * 0.32) as i32, (s * 0.48) as i32, (s * 0.36) as i32, (s * 0.12) as i32, gold);
        cv.fill_rect((s * 0.44) as i32, (s * 0.58) as i32, (s * 0.12) as i32, (s * 0.18) as i32, gold);
        cv.fill_rect((s * 0.28) as i32, (s * 0.76) as i32, (s * 0.44) as i32, (s * 0.12) as i32, gold_hi);
        // Handles
        cv.stroke_rect((s * 0.12) as i32, (s * 0.20) as i32, (s * 0.12) as i32, (s * 0.20) as i32, gold);
        cv.stroke_rect((s * 0.76) as i32, (s * 0.20) as i32, (s * 0.12) as i32, (s * 0.20) as i32, gold);
    } else {
        // Medal ribbon + medallion
        cv.line(s * 0.32, s * 0.10, s * 0.48, s * 0.42, 2.4, ribbon);
        cv.line(s * 0.68, s * 0.10, s * 0.52, s * 0.42, 2.4, ribbon);
        cv.circle(s * 0.50, s * 0.64, s * 0.25, gold, Some(gold_hi));
        cv.circle(s * 0.50, s * 0.64, s * 0.12, gold_hi, None);
    }
    cv.to_slint_image()
}

/// Render clean Attack vs Defence quadrant background + league-average crosshairs.
/// Interactive club logos are overlaid in Slint using normalized (x_frac, y_frac) coordinates.
pub fn render_attack_defence_map(x_avg_frac: f32, y_avg_frac: f32, w: usize, h: usize) -> Image {
    let mut cv = Canvas::new(w, h, Rgba(16, 19, 24, 255));
    let pad = 12.0_f32;
    let pw = (w as f32 - 2.0 * pad).max(10.0);
    let ph = (h as f32 - 2.0 * pad).max(10.0);
    let mx = pad + x_avg_frac.clamp(0.05, 0.95) * pw;
    let my = pad + y_avg_frac.clamp(0.05, 0.95) * ph;
    // Subtle quadrant tints (top-right emerald dominant, bottom-left faint crimson)
    cv.fill_rect(mx as i32, pad as i32, ((pad + pw) - mx).max(0.0) as i32, (my - pad).max(0.0) as i32, Rgba(22, 101, 52, 30));
    cv.fill_rect(pad as i32, my as i32, (mx - pad).max(0.0) as i32, ((pad + ph) - my).max(0.0) as i32, Rgba(153, 27, 27, 26));
    // Border + average crosshairs
    cv.stroke_rect(pad as i32, pad as i32, pw as i32, ph as i32, Rgba(42, 49, 60, 255));
    cv.line(mx, pad, mx, pad + ph, 1.0, Rgba(78, 92, 112, 190));
    cv.line(pad, my, pad + pw, my, 1.0, Rgba(78, 92, 112, 190));
    cv.to_slint_image()
}
