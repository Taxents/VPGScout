//! Read Studio's pinned, versioned NPZ schema without a Python process.
//! The archive is never extracted to disk. Ten required arrays and optional
//! sparse camera yaw have fixed byte order, shapes, size caps and checksums.
use crate::scouting_videos::sha;
use flate2::read::DeflateDecoder;
use std::collections::BTreeMap;
use std::io::Read;
use std::path::Path;

const MAX_FILE: u64 = 16 << 20;
const MAX_PAYLOAD: usize = 64 << 20;
pub const LIVE: u8 = 1;
pub const CUT: u8 = 2;
pub const STOP: u8 = 4;
pub const AIR: u8 = 8;
const CAMERA: u8 = 16;
pub const RESTART: u8 = 64;
pub const PHASE: u8 = 128;
pub const BALL: usize = 22;
pub const SLOTS: usize = 23;
const CORRUPT: &str = "The timeline is damaged or incompatible";
type Result<T> = std::result::Result<T, &'static str>;

fn u16_at(data: &[u8], i: usize) -> Result<usize> {
    Ok(u16::from_le_bytes(data.get(i..i + 2).ok_or(CORRUPT)?.try_into().unwrap()) as usize)
}
fn u32_at(data: &[u8], i: usize) -> Result<usize> {
    Ok(u32::from_le_bytes(data.get(i..i + 4).ok_or(CORRUPT)?.try_into().unwrap()) as usize)
}
struct Array {
    dtype: String,
    dims: Vec<usize>,
    bytes: Vec<u8>,
}
impl Array {
    fn parse(mut bytes: Vec<u8>) -> Result<Self> {
        if !bytes.starts_with(b"\x93NUMPY\x01\x00") {
            return Err(CORRUPT);
        }
        let header = 10 + u16_at(&bytes, 8)?;
        let h = std::str::from_utf8(bytes.get(10..header).ok_or(CORRUPT)?).map_err(|_| CORRUPT)?;
        let (dtype, shape) = h
            .trim()
            .strip_prefix("{'descr': '")
            .and_then(|s| s.strip_suffix("), }"))
            .and_then(|s| s.split_once("', 'fortran_order': False, 'shape': ("))
            .ok_or(CORRUPT)?;
        let width = match dtype {
            "|u1" => 1,
            "<i2" => 2,
            "<i4" | "<u4" | "<f4" => 4,
            "<i8" => 8,
            _ => return Err(CORRUPT),
        };
        let dims = shape
            .trim_end_matches(',')
            .split(',')
            .map(|s| s.trim().parse::<usize>().map_err(|_| CORRUPT))
            .collect::<Result<Vec<_>>>()?;
        let size = dims
            .iter()
            .try_fold(width, |a: usize, &b| a.checked_mul(b))
            .ok_or(CORRUPT)?;
        if dims.len() > 3 || bytes.len() - header != size {
            return Err(CORRUPT);
        }
        let dtype = dtype.to_string();
        bytes.drain(..header);
        Ok(Self { dtype, dims, bytes })
    }
    fn check(&self, dtype: &str, shape: &[usize]) -> Result<()> {
        if self.dtype == dtype && self.dims == shape {
            Ok(())
        } else {
            Err(CORRUPT)
        }
    }
    fn short(&self, i: usize) -> i16 {
        i16::from_le_bytes(self.bytes[2 * i..2 * i + 2].try_into().unwrap())
    }
    fn float(&self, i: usize) -> f32 {
        f32::from_le_bytes(self.bytes[4 * i..4 * i + 4].try_into().unwrap())
    }
}

fn unpack(raw: &[u8]) -> Result<BTreeMap<String, Array>> {
    let n = raw.len();
    if n < 22
        || n > MAX_FILE as usize
        || &raw[n - 22..n - 18] != b"PK\x05\x06"
        || !matches!(u16_at(raw, n - 14)?, 10 | 11)
        || u16_at(raw, n - 12)? != u16_at(raw, n - 14)?
        || u16_at(raw, n - 2)? != 0
    {
        return Err(CORRUPT);
    }
    let start = u32_at(raw, n - 6)?;
    if start + u32_at(raw, n - 10)? != n - 22 {
        return Err(CORRUPT);
    }
    let mut at = 0;
    let mut central = start;
    let mut budget = MAX_PAYLOAD;
    let mut result = BTreeMap::new();
    let entries = u16_at(raw, n - 12)?;
    for _ in 0..entries {
        let head = raw.get(at..at + 30).ok_or(CORRUPT)?;
        let info = raw.get(central..central + 46).ok_or(CORRUPT)?;
        if !head.starts_with(b"PK\x03\x04")
            || !info.starts_with(b"PK\x01\x02")
            || u16_at(head, 6)? != 0
            || u16_at(head, 8)? != 8
            || u32_at(info, 42)? != at
            || head[6..28] != info[8..30]
        {
            return Err(CORRUPT);
        }
        let crc = u32_at(head, 14)?;
        let packed = u32_at(head, 18)?;
        let length = u32_at(head, 22)?;
        budget = budget.checked_sub(length).ok_or(CORRUPT)?;
        let count = u16_at(head, 26)?;
        if count > 24 {
            return Err(CORRUPT);
        }
        let name = raw.get(at + 30..at + 30 + count).ok_or(CORRUPT)?;
        if raw.get(central + 46..central + 46 + count) != Some(name) {
            return Err(CORRUPT);
        }
        let key = std::str::from_utf8(name)
            .ok()
            .and_then(|t| t.strip_suffix(".npy"))
            .ok_or(CORRUPT)?;
        if !matches!(
            key,
            "meta"
                | "pts"
                | "flags"
                | "xy"
                | "source"
                | "z"
                | "camera"
                | "yaw"
                | "disputes"
                | "sigma"
                | "repairs"
        ) || result.contains_key(key)
        {
            return Err(CORRUPT);
        }
        at += 30 + count + u16_at(head, 28)?;
        central += 46 + count + u16_at(info, 30)? + u16_at(info, 32)?;
        let body = raw.get(at..at + packed).ok_or(CORRUPT)?;
        let mut plain = Vec::with_capacity(length);
        DeflateDecoder::new(body)
            .take(length as u64 + 1)
            .read_to_end(&mut plain)
            .map_err(|_| CORRUPT)?;
        if plain.len() != length || crc32fast::hash(&plain) as usize != crc {
            return Err(CORRUPT);
        }
        result.insert(key.to_owned(), Array::parse(plain)?);
        at += packed;
    }
    if at != start || central != n - 22 || result.contains_key("yaw") != (entries == 11) {
        return Err(CORRUPT);
    }
    Ok(result)
}

#[derive(Default, Clone, Copy, Debug)]
pub struct Point {
    pub x: f32,
    pub y: f32,
    pub code: u8,
    pub sigma: u8,
    pub disputed: bool,
}
impl Point {
    pub fn supported(&self) -> bool {
        (1..=6).contains(&self.code)
    }
    pub fn direct(&self) -> bool {
        matches!(self.code, 1 | 3 | 4)
    }
    pub fn source(&self) -> &'static str {
        match self.code {
            1 => "Radar",
            2 => "Interpolated",
            3 => "Second feed",
            4 => "Pitch",
            5 => "Bridged",
            6 => "Estimated",
            7 => "Shape only",
            _ => "Unseen",
        }
    }
}

#[derive(Default, Clone, Copy)]
pub struct Frame {
    pub flags: u8,
    pub points: [Point; SLOTS],
    pub missing_kicker: bool,
    pub height: Option<f32>,
    pose: Option<[f32; 6]>,
    yaw: f32,
    axis_ratio_delta: f32,
}
impl Frame {
    pub fn live(&self) -> bool {
        self.flags & LIVE != 0
    }
    pub fn gap(&self) -> bool {
        self.live() && (self.missing_kicker || self.points.iter().any(|p| !p.supported()))
    }
    pub fn footprint(&self) -> Option<[[f32; 2]; 4]> {
        let [cx, cy, scale, _, lens, ratio] = self.pose?;
        if !(0.001..=1.).contains(&scale)
            || !(0.05..=3.).contains(&ratio)
            || lens.abs() * 270. >= 0.95
        {
            return None;
        }
        let (sin, cos) = self.yaw.sin_cos();
        let aspect = 1. + self.axis_ratio_delta;
        Some(
            [[-480., -270.], [480., -270.], [480., 270.], [-480., 270.]].map(|[u, v]| {
                let f = scale / (1. + lens * v);
                let x = u * (105. / 194.) * f;
                let y = v * (68. / 106.) / ratio * f;
                [cx + cos*x - sin*aspect*y, cy + cos*y + sin/aspect*x]
            }),
        )
    }
}

/// Camera centres already use the corrected field axes. The rotation needs
/// their scale ratio on the two cross-terms, never a second translation.
fn attach_yaw(frames: &mut [Frame], yaw: &Array, meta: &serde_json::Value) -> Result<()> {
    let rows = yaw.bytes.len() / 8;
    yaw.check("<i4", &[rows, 2])?;
    if rows == 0 || rows > frames.len() {
        return Err(CORRUPT);
    }
    let mut next = 0;
    for i in 0..rows {
        let tick = u32_at(&yaw.bytes, 8*i)?;
        let angle = u32_at(&yaw.bytes, 8*i+4)? as i32;
        if tick < next || angle == 0 || angle.unsigned_abs() > 240_000 {
            return Err(CORRUPT);
        }
        let frame = frames.get_mut(tick).filter(|f| f.pose.is_some()).ok_or(CORRUPT)?;
        frame.yaw = (angle as f64 / 1e6) as f32;
        next = tick + 1;
    }
    if let Some(metric) = meta.get("pitch_metric") {
        let mut stop = 0;
        for knot in metric.as_array().ok_or(CORRUPT)? {
            let r = knot.as_array().filter(|v| v.len()==12).ok_or(CORRUPT)?;
            let a = r[0].as_u64().ok_or(CORRUPT)? as usize;
            let b = r[1].as_u64().ok_or(CORRUPT)? as usize;
            if a < stop || a >= b || b > frames.len() {
                return Err(CORRUPT);
            }
            stop = b;
            let scale = |i: usize| r[i].as_f64().filter(|v| (0.9..=1.).contains(v)).ok_or(CORRUPT);
            let (x0, x1, y0, y1) = (scale(2)?, scale(6)?, scale(3)?, scale(7)?);
            for (j, f) in frames[a..b].iter_mut().enumerate() {
                let t = j as f64 / (b-a) as f64;
                f.axis_ratio_delta = ((x0 + t*(x1-x0)) / (y0 + t*(y1-y0)) - 1.) as f32;
            }
        }
    }
    Ok(())
}

/// The tracker can see a corner taker far from every filled slot. Keep
/// the original dots for inspection and report the incomplete set in gaps.
fn attach_corner_conflicts(frames: &mut [Frame], meta: &serde_json::Value) -> Result<()> {
    let Some(rows) = meta.get("corner_conflicts") else { return Ok(()) };
    let rows = rows.as_array().filter(|r| r.len() <= frames.len()).ok_or(CORRUPT)?;
    if rows.is_empty() {
        return Ok(());
    }
    let setups = meta["corner_setups"].as_array().filter(|r| r.len() <= frames.len()).ok_or(CORRUPT)?;
    let n = frames.len() as u64;
    let tick = |v: &serde_json::Value| {
        v.as_u64().filter(|&t| t < n).map(|t| t as usize).ok_or(CORRUPT)
    };
    let mut holds = BTreeMap::new();
    for setup in setups {
        let row = setup.as_array().filter(|r| r.len() == 5).ok_or(CORRUPT)?;
        let (a, b, release) = (tick(&row[0])?, tick(&row[1])?, tick(&row[2])?);
        if a >= b || b >= release || holds.insert(a, (b, release)).is_some() {
            return Err(CORRUPT);
        }
    }
    let mut next = 0;
    for value in rows {
        let row = value.as_array().filter(|r| r.len() == 5).ok_or(CORRUPT)?;
        let (a, b, release) = (tick(&row[0])?, tick(&row[1])?, tick(&row[2])?);
        let (first, last) = (tick(&row[3])?, tick(&row[4])?);
        if holds.get(&a) != Some(&(b, release)) || first < next || first < a || last < first || last > b {
            return Err(CORRUPT);
        }
        for f in &mut frames[first..=last] {
            if !f.live() || f.flags & (AIR | PHASE | CAMERA | STOP | RESTART) != (CAMERA | STOP | RESTART)
                || f.points[..BALL].iter().any(|p| !p.supported())
            {
                return Err(CORRUPT);
            }
            f.missing_kicker = true;
        }
        next = last + 1;
    }
    Ok(())
}

pub struct Track {
    pub times: Vec<f64>,
    pub frames: Vec<Frame>,
    pub start_us: i64,
    pub second_half: Option<(usize, f64)>,
}

impl Track {
    /// Half-open ranges on the original evidence clock, not the animation
    /// clock. A cut or dropped stretch of video ends the current interval.
    pub fn gaps(&self) -> Vec<std::ops::Range<usize>> {
        let mut spans: Vec<std::ops::Range<usize>> = Vec::new();
        for (i, f) in self.frames.iter().enumerate() {
            if !f.gap() {
                continue;
            }
            if let Some(last) = spans.last_mut().filter(|r| r.end == i) {
                if f.flags & CUT == 0 && self.times[i] - self.times[i - 1] <= 0.36 {
                    last.end += 1;
                    continue;
                }
            }
            spans.push(i..i + 1);
        }
        spans
    }

    /// Step by observed presentation timestamps, including variable frame
    /// intervals. When between samples, previous goes to the current sample.
    pub fn step(&self, seconds: f64, forward: bool) -> f64 {
        let mut i = self.tick(seconds);
        if forward {
            i = (i + 1).min(self.times.len() - 1);
        } else if seconds <= self.times[i] + 1e-8 {
            i = i.saturating_sub(1);
        }
        self.times[i]
    }

    pub fn load(db: &Path, mid: i32, rev: &str, relative: &str, digest: &str) -> Result<Self> {
        if mid <= 0
            || rev.len() != 64
            || !rev.bytes().all(|b| b.is_ascii_hexdigit())
            || relative != format!("timelines/{mid}/{rev}.npz")
        {
            return Err(CORRUPT);
        }
        let root = db
            .parent()
            .ok_or(CORRUPT)?
            .canonicalize()
            .map_err(|_| CORRUPT)?;
        let file = root.join(relative);
        if file.canonicalize().map_err(|_| "Timeline unavailable")? != file {
            return Err(CORRUPT);
        }
        let mut bytes = Vec::new();
        std::fs::File::open(file)
            .and_then(|f| f.take(MAX_FILE + 1).read_to_end(&mut bytes))
            .map_err(|_| "Timeline unavailable")?;
        if bytes.len() > MAX_FILE as usize || sha(&bytes) != digest {
            return Err("Timeline checksum failed");
        }
        Self::decode(mid, &bytes)
    }

    fn decode(mid: i32, bytes: &[u8]) -> Result<Self> {
        let parts = unpack(bytes)?;
        let meta = &parts["meta"];
        meta.check("|u1", &[meta.bytes.len()])?;
        let m: serde_json::Value = serde_json::from_slice(&meta.bytes).map_err(|_| CORRUPT)?;
        if m["match_id"] != mid || m["version"] != 3 {
            return Err(CORRUPT);
        }
        let num = m["timebase"][0]
            .as_i64()
            .filter(|n| *n > 0)
            .ok_or(CORRUPT)?;
        let den = m["timebase"][1]
            .as_i64()
            .filter(|n| *n > 0)
            .ok_or(CORRUPT)?;
        let flags = &parts["flags"].bytes;
        let n = flags.len();
        if !(1..=100_000).contains(&n) {
            return Err(CORRUPT);
        }
        parts["flags"].check("|u1", &[n])?;
        parts["pts"].check("<i8", &[n])?;
        parts["xy"].check("<i2", &[2, SLOTS, n])?;
        parts["source"].check("|u1", &[SLOTS, n])?;
        parts["sigma"].check("|u1", &[SLOTS, n])?;
        parts["z"].check("<i2", &[n])?;
        parts["camera"].check("<f4", &[6, n])?;
        parts["disputes"].check("<u4", &[n])?;
        let repairs = &parts["repairs"];
        repairs.check("<i4", &[repairs.bytes.len() / 24, 6])?;
        let mut times = Vec::with_capacity(n);
        let mut frames = Vec::with_capacity(n);
        let mut t = 0_i64;
        let mut origin = m["origin_pts"].as_i64();
        let start_us = m["start_us"].as_i64().unwrap_or_default();
        let mut xy = [[0_i16; 2]; SLOTS];
        let delta = &parts["xy"];
        let source = &parts["source"].bytes;
        let sigma = &parts["sigma"].bytes;
        for (i, &flag) in flags.iter().enumerate() {
            let dt = i64::from_le_bytes(parts["pts"].bytes[8 * i..8 * i + 8].try_into().unwrap());
            if i > 0 && dt <= 0 {
                return Err(CORRUPT);
            }
            t = t.checked_add(dt).ok_or(CORRUPT)?;
            let seconds = t.checked_sub(*origin.get_or_insert(t)).ok_or(CORRUPT)? as f64
                * num as f64
                / den as f64;
            if !(-10.0..=86400.).contains(&seconds) {
                return Err(CORRUPT);
            }
            times.push(seconds);
            let mut frame = Frame {
                flags: flag,
                ..Default::default()
            };
            let disputed = u32_at(&parts["disputes"].bytes, 4 * i)?;
            for (slot, z) in xy.iter_mut().enumerate() {
                let j = slot * n + i;
                let code = source[j];
                if code > 7 || (code != 0 && !frame.live()) {
                    return Err(CORRUPT);
                }
                z[0] = z[0].wrapping_add(delta.short(j));
                z[1] = z[1].wrapping_add(delta.short(j + SLOTS * n));
                frame.points[slot] = Point {
                    x: 52.5 + f32::from(z[0]) / 500.,
                    y: 34. + f32::from(z[1]) / 500.,
                    code,
                    sigma: sigma[j],
                    disputed: disputed & (1 << slot) != 0,
                };
            }
            let z = parts["z"].short(i);
            if z != i16::MIN {
                if z.unsigned_abs() > 4000 {
                    return Err(CORRUPT);
                }
                frame.height = Some(f32::from(z) / 100.);
            }
            if flag & CAMERA != 0 {
                let pose = std::array::from_fn(|r| parts["camera"].float(r * n + i));
                if !pose.iter().all(|t| t.is_finite()) {
                    return Err(CORRUPT);
                }
                frame.pose = Some(pose);
            }
            frames.push(frame);
        }
        if let Some(yaw) = parts.get("yaw") {
            attach_yaw(&mut frames, yaw, &m)?;
        }
        attach_corner_conflicts(&mut frames, &m)?;
        let second_half = if let Some(parts) = m.get("local_parts") {
            let pair = parts.as_array().filter(|v| v.len() == 2).ok_or(CORRUPT)?;
            let cut = pair[1]["tick"].as_u64().ok_or(CORRUPT)? as usize;
            let base = pair[1]["start_us"].as_i64().ok_or(CORRUPT)? as f64 / 1e6;
            if cut == 0 || cut >= n || flags[cut] & CUT == 0 || base <= 0.
                || base < times[cut - 1] || base > times[cut] + 1e-6 {
                return Err(CORRUPT);
            }
            Some((cut, base))
        } else {
            None
        };
        Ok(Self {
            times,
            frames,
            start_us,
            second_half,
        })
    }

    pub fn file_clock(&self, tick: usize, seconds: f64) -> (Option<u8>, f64) {
        match self.second_half {
            Some((cut, base)) if tick >= cut => (Some(2), (seconds - base).max(0.)),
            Some(_) => (Some(1), seconds),
            None => (None, self.start_us as f64 / 1e6 + seconds),
        }
    }

    pub fn end(&self) -> f64 {
        *self.times.last().unwrap()
    }
    pub fn tick(&self, seconds: f64) -> usize {
        self.times
            .partition_point(|&v| v <= seconds)
            .saturating_sub(1)
    }
    fn linked(&self, i: usize) -> bool {
        i + 1 < self.times.len()
            && self.frames[i].live()
            && self.frames[i + 1].live()
            && self.frames[i + 1].flags & (CUT | PHASE | RESTART) == 0
            && self.frames[i].flags & (STOP | PHASE | RESTART) == 0
            && self.frames[i + 1].flags & STOP == 0
            && self.times[i + 1] - self.times[i] <= 0.36
    }
    pub fn sample(&self, seconds: f64) -> (usize, Frame) {
        let i = self.tick(seconds);
        let mut frame = self.frames[i];
        if !self.linked(i) {
            return (i, frame);
        }
        let dt = (self.times[i + 1] - self.times[i]) as f32;
        let u = ((seconds - self.times[i]) as f32 / dt).clamp(0., 1.);
        if u <= 0. {
            return (i, frame);
        }
        let next = &self.frames[i + 1];
        let before = i.checked_sub(1).filter(|&j| self.linked(j));
        let after = self.linked(i + 1).then_some(i + 2);
        for (slot, p) in frame.points.iter_mut().enumerate() {
            let q = next.points[slot];
            if !p.supported() || !q.supported() || p.disputed || q.disputed {
                continue;
            }
            // Estimated transitions use only their own neighboring span.
            // Avoid pulling a name or direction through a disputed tracklet.
            let prior = before.and_then(|j| {
                let z = self.frames[j].points[slot];
                (z.supported() && !z.disputed)
                    .then_some((z, (self.times[i] - self.times[j]) as f32))
            });
            let later = after.and_then(|j| {
                let z = self.frames[j].points[slot];
                (z.supported() && !z.disputed)
                    .then_some((z, (self.times[j] - self.times[i + 1]) as f32))
            });
            let interpolate = |get: fn(Point) -> f32| {
                let a = get(*p);
                let b = get(q);
                let d = b - a;
                let left = prior.map(|(z, t)| (a - get(z)) * dt / t).unwrap_or(d);
                let right = later.map(|(z, t)| (get(z) - b) * dt / t).unwrap_or(d);
                hermite(a, b, left, right, u)
            };
            let (x, y) = (interpolate(|p| p.x), interpolate(|p| p.y));
            p.x = x;
            p.y = y;
            if !q.direct() && p.direct() {
                p.code = q.code
            }
        }
        if let (Some(a), Some(b)) = (frame.pose, next.pose) {
            frame.pose = Some(std::array::from_fn(|j| a[j] + (b[j] - a[j]) * u));
            frame.yaw += (next.yaw - frame.yaw) * u;
            frame.axis_ratio_delta += (next.axis_ratio_delta - frame.axis_ratio_delta) * u;
        }
        if let (Some(a), Some(b)) = (frame.height, next.height) {
            if frame.points[BALL].supported() && next.points[BALL].supported()
                && !frame.points[BALL].disputed && !next.points[BALL].disputed
                && frame.flags & AIR != 0 && next.flags & AIR != 0 {
                frame.height = Some(a + (b - a) * u);
            }
        }
        (i, frame)
    }
}

// Monotone cubic Hermite. Limit tangents at direction changes, with no
// overshoot into the stands or preceding a sharp reversal of ball direction.
fn hermite(a: f32, b: f32, left: f32, right: f32, u: f32) -> f32 {
    let d = b - a;
    if d.abs() < 1e-6 {
        return a;
    }
    let tangent = |v: f32| {
        if v * d <= 0. {
            0.
        } else {
            2. * v * d / (v + d)
        }
    };
    let v = 1. - u;
    let value = a + (3. - 2. * u) * u * u * d + u * v * (v * tangent(left) - u * tangent(right));
    value.clamp(a.min(b), a.max(b))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn corner_gap_keeps_all_dots_and_inclusive_boundaries() {
        let frame = Frame { flags: LIVE | STOP | RESTART | CAMERA,
            points: [Point { code: 1, ..Default::default() }; SLOTS], ..Default::default() };
        let meta = serde_json::json!({"corner_setups":[[0,4,5,0.2,68]],
                                     "corner_conflicts":[[0,4,5,1,1],[0,4,5,3,4]]});
        let mut frames = [frame; 6];
        attach_corner_conflicts(&mut frames, &meta).unwrap();
        assert_eq!(frames.map(|f| f.gap()), [false, true, false, true, true, false]);
        assert!(frames[3].points.iter().all(Point::direct));
        for bad in [serde_json::json!([[0,4,5,4,5]]), serde_json::json!([[0,4,6,1,1]]),
                    serde_json::json!([[0,4,5,0,2],[0,4,5,2,3]]), serde_json::json!([[0,3,5,1,1]])] {
            let mut altered = meta.clone();
            altered["corner_conflicts"] = bad;
            assert!(attach_corner_conflicts(&mut [frame; 6], &altered).is_err());
        }
        frames[1].flags = LIVE;
        assert!(attach_corner_conflicts(&mut frames, &meta).is_err());
    }

    #[test]
    #[ignore = "development timelines with verified corner metadata"]
    fn native_corner_gap_matches_python_evidence() {
        let root = std::path::PathBuf::from(std::env::var_os("SIEGE_CORNER_SAMPLE").unwrap());
        for (job, mid, expected, missing) in [(8,1656146,27,1316), (13,1654214,11,1454),
                                               (14,1654215,4,1011), (18,1664572,14,1536)] {
            let path = root.join(format!("{job:02}-corner.npz"));
            let track = Track::decode(mid, &std::fs::read(path).unwrap()).unwrap();
            assert_eq!(track.frames.iter().filter(|f| f.missing_kicker).count(), expected);
            assert_eq!(track.gaps().iter().map(|g| g.len()).sum::<usize>(), missing);
        }
    }
    fn rotations(rows: &[[i32; 2]]) -> Array {
        Array {
            dtype: "<i4".into(), dims: vec![rows.len(), 2],
            bytes: rows.iter().flatten().flat_map(|x| x.to_le_bytes()).collect(),
        }
    }
    #[test]
    fn projected_rotation_uses_the_two_field_scales_and_source_clock() {
        let frame = Frame { pose: Some([50., 33., 0.1, 0., 0., 0.6]), flags: LIVE|CAMERA,
                            ..Default::default() };
        let mut data = Track { frames: vec![frame; 3], times: vec![0., 0.15, 0.32],
                               start_us: 0, second_half: None };
        let meta = serde_json::json!({"pitch_metric":[[0,2,0.9,1,0,0,1,1,0,0,10,12]]});
        attach_yaw(&mut data.frames,&rotations(&[[1,-100_000],[2,200_000]]),&meta).unwrap();
        assert_eq!(frame.footprint(),data.frames[0].footprint());
        let corner = data.frames[1].footprint().unwrap()[2];
        let (s,c) = (-0.1_f32).sin_cos();
        let (u,v) = (48.*105./194.,27.*68./106./0.6);
        assert!((corner[0]-(50.+c*u-s*0.95*v)).abs()<0.00002);
        assert!((corner[1]-(33.+c*v+s/0.95*u)).abs()<0.00002);
        assert!((data.sample(0.075).1.yaw+0.05).abs()<0.00001);
    }
    #[test]
    fn sparse_camera_rotations_require_order_bounds_and_an_observed_pose() {
        let mut frames = [Frame { pose: Some([0.;6]), ..Default::default() },Frame::default()];
        for invalid in [vec![],vec![[1,30]],vec![[0,0]],vec![[2,1]],vec![[0,240001]],
                        vec![[-1,-1]],vec![[0,100],[0,200]],vec![[0,i32::MIN]]] {
            assert!(attach_yaw(&mut frames,&rotations(&invalid),&serde_json::json!({})).is_err());
        }
        let bad = serde_json::json!({"pitch_metric":[[0,2,1,0,0,0,1,1,0,0,0,0]]});
        assert!(attach_yaw(&mut frames,&rotations(&[[0,1]]),&bad).is_err());
    }
    #[test]
    fn live_gaps_and_variable_rate_steps() {
        let mut observed = Frame { flags: LIVE, ..Default::default() };
        observed.points.fill(Point { code: 4, ..Default::default() });
        let mut gap = observed;
        gap.points[BALL].code = 7;
        let mut cut = gap;
        cut.flags |= CUT;
        let data = Track {
            frames: vec![observed, gap, gap, cut, gap, Frame::default(), gap],
            times: vec![0.05, 0.18, 0.37, 0.54, 2.0, 2.18, 2.31],
            start_us: 0, second_half: Some((3, 0.5)),
        };
        assert_eq!(data.file_clock(2, 0.37), (Some(1), 0.37));
        assert_eq!(data.file_clock(3, 0.75), (Some(2), 0.25));
        assert_eq!(data.gaps(), vec![1..3, 3..4, 4..5, 6..7]);
        assert_eq!(data.step(0.37, true), 0.54);
        assert_eq!(data.step(0.37, false), 0.18);
        assert_eq!(data.step(0.38, false), 0.37);
        assert_eq!(data.step(2.31, true), 2.31);
        assert_eq!(data.step(0.05, false), 0.05);
    }
    #[test]
    fn disputed_flight_cannot_borrow_height() {
        let mut f = Frame { flags: LIVE | AIR, height: Some(1.), ..Default::default() };
        f.points[BALL].code = 4;
        let mut data = Track { frames: vec![f,f], times: vec![0.,0.2], start_us: 0, second_half: None };
        data.frames[1].height = Some(3.);
        assert_eq!(data.sample(0.1).1.height, Some(2.));
        data.frames[1].points[BALL].disputed = true;
        assert_eq!(data.sample(0.1).1.height, Some(1.));
        data.frames[1].points[BALL].disputed = false;
        data.frames[1].flags = LIVE;
        assert_eq!(data.sample(0.1).1.height, Some(1.));
    }
    #[test]
    fn monotone_and_cut_safe() {
        for n in 0..=100 {
            let u = n as f32 / 100.;
            for l in [-80., -1., 0., 1., 44.] {
                for r in [-19., 0., 1., 99.] {
                    assert!((1.0..=2.0).contains(&hermite(1., 2., l, r, u)));
                }
            }
        }
        let mut a = Frame {
            flags: LIVE,
            ..Default::default()
        };
        a.points[0] = Point {
            x: 12.,
            code: 1,
            ..Default::default()
        };
        let mut b = a;
        b.points[0].x = 14.;
        let mut data = Track {
            frames: vec![a, b],
            times: vec![0., 0.17],
            start_us: 0, second_half: None,
        };
        assert_eq!(data.sample(0.085).1.points[0].x, 13.);
        data.frames[1].flags |= CUT;
        assert_eq!(data.sample(0.085).1.points[0].x, 12.);
        data.frames[1].flags = LIVE;
        data.frames[1].points[0].disputed = true;
        assert_eq!(data.sample(0.085).1.points[0].x, 12.);
        data.frames[1].points[0].code = 0;
        assert_eq!(data.sample(0.17).1.points[0].code, 0);
        assert!(Track::decode(1, b"bad").is_err());
    }
    #[test]
    #[ignore = "requires the isolated migrated match archive"]
    fn native_track_round_trip() {
        let db = std::path::PathBuf::from(std::env::var_os("SIEGE_TEST_LIBRARY").unwrap());
        assert!(db.is_absolute() && db.components().any(|c| c.as_os_str() == "validation"));
        let c =
            rusqlite::Connection::open_with_flags(&db, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
                .unwrap();
        let mut stmt=c.prepare("SELECT match_id,revision_sha,timeline_path,timeline_sha,live_ticks,supported_ticks,direct_ticks
              FROM match_video_runs WHERE timeline_sha IS NOT NULL").unwrap();
        let mut rows = stmt.query([]).unwrap();
        let mut totals = [0_usize; 4];
        while let Some(row) = rows.next().unwrap() {
            let s = |i: usize| row.get::<_, String>(i).unwrap();
            let m = row.get(0).unwrap();
            let x = Track::load(&db, m, &s(1), &s(2), &s(3)).unwrap();
            let live = x.frames.iter().filter(|f| f.live());
            let counts = [
                live.clone().count(),
                live.clone()
                    .filter(|f| f.points.iter().all(Point::supported))
                    .count(),
                live.filter(|f| f.points.iter().all(Point::direct)).count(),
            ];
            assert_eq!(
                counts,
                [
                    row.get::<_,usize>(4).unwrap(),
                    row.get::<_,usize>(5).unwrap(),
                    row.get::<_,usize>(6).unwrap()
                ]
            );
            totals[0] += 1;
            for k in 0..3 {
                totals[k + 1] += counts[k]
            }
            assert_eq!(x.tick(x.end()), x.times.len() - 1);
            if m == 1658000 {
                assert_eq!(x.start_us, 3755000000);
                assert_eq!(x.times[300], 50.);
                assert!(x.frames.iter().filter_map(Frame::footprint).count() > 1500);
                assert!(Track::load(&db, m, &s(1), &s(2), "stale").is_err());
                assert!(Track::load(&db, m, &s(1), "../old.npz", &s(3)).is_err());
            }
        }
        eprintln!(
            "Verified {} native timelines, {} live frames, {} supported, {} direct",
            totals[0], totals[1], totals[2], totals[3]
        );
        assert!(totals[0] >= 12);
    }
}
