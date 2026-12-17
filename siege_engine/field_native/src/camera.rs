//! Initial, shot-local pose fit for the fixed-width detector arrays.
//! Inputs and output have the same layouts as the portable Python path.
//! Keep the iterative fit in f64. Only the final pose is stored in f32.

type Point = [f64; 2];
type Pose = [f64; 6];
const FEET: usize = 32;
const DOTS: usize = 48;
const LINES: usize = 24;
const SX: f64 = 105. / 194.;
const SY: f64 = 68. / 106.;
const NONE: usize = usize::MAX;

#[derive(Default)]
struct Pairs {
    indices: [[usize; 2]; FEET],
    distance: [f64; FEET],
    count: usize,
}

impl Pairs {
    fn median(&mut self) -> f64 {
        let n = self.count;
        if n == 0 {
            return f64::INFINITY;
        }
        self.distance[..n].sort_unstable_by(f64::total_cmp);
        (self.distance[n / 2] + self.distance[(n - 1) / 2]) * 0.5
    }
}

#[inline]
fn ray([x, y]: Point, lens: f64, ratio: f64) -> Point {
    let den = 1. + lens * (y - 270.);
    [(x - 480.) * SX / den, (y - 270.) * SY / ratio / den]
}

/// Rectangular primal-dual assignment. Each augmentation finds the cheapest
/// alternating path to an unused column. The smaller side supplies the rows.
/// A tied free column avoids rerouting a previous row on a flat cost.
pub(super) fn assign(cost: &[f64], height: usize, width: usize) -> [usize; FEET] {
    let mut assigned = [NONE; FEET];
    let mut owner = [NONE; DOTS];
    let mut u = [0.; FEET];
    let mut v = [0.; DOTS];
    for row in 0..height {
        let mut pending = [0; DOTS];
        for (k, col) in pending[..width].iter_mut().enumerate() {
            *col = width - 1 - k;
        }
        let mut remaining = width;
        let mut from = [NONE; DOTS];
        let mut dist = [f64::INFINITY; DOTS];
        let mut visited = [false; DOTS];
        let mut i = row;
        let mut minimum = 0.;
        let mut sink;
        loop {
            let mut smallest = f64::INFINITY;
            let mut pick = 0;
            for (k, &j) in pending[..remaining].iter().enumerate() {
                let path = minimum + cost[i * width + j] - u[i] - v[j];
                if path < dist[j] {
                    dist[j] = path;
                    from[j] = i;
                }
                if dist[j] < smallest || (dist[j] == smallest && owner[j] == NONE) {
                    smallest = dist[j];
                    pick = k;
                }
            }
            minimum = smallest;
            sink = pending[pick];
            visited[sink] = true;
            remaining -= 1;
            pending[pick] = pending[remaining];
            if owner[sink] == NONE {
                break;
            }
            i = owner[sink];
        }
        u[row] += minimum;
        for j in 0..width {
            if !visited[j] {
                continue;
            }
            let adjustment = minimum - dist[j];
            v[j] -= adjustment;
            if owner[j] != NONE {
                u[owner[j]] += adjustment;
            }
        }
        loop {
            let r = from[sink];
            owner[sink] = r;
            std::mem::swap(&mut sink, &mut assigned[r]);
            if r == row {
                break;
            }
        }
    }
    assigned
}

fn align(rays: &[Point], dots: &[Point], centre: Point, scale: f64, gate: f64) -> Pairs {
    let mut cost = [0.; FEET * DOTS];
    let (a, b) = (rays.len(), dots.len());
    let transposed = a > b;
    for (i, p) in rays.iter().enumerate() {
        let x = centre[0] + scale * p[0];
        let y = centre[1] + scale * p[1];
        for (j, q) in dots.iter().enumerate() {
            let dx = x - q[0];
            let dy = y - q[1];
            let k = if transposed { j * a + i } else { i * b + j };
            cost[k] = (dx * dx + dy * dy).sqrt().min(gate + 1e-4);
        }
    }
    let mut mapping = assign(&cost, a.min(b), a.max(b));
    if transposed {
        let old = mapping;
        mapping.fill(NONE);
        for (j, &i) in old[..b].iter().enumerate() {
            mapping[i] = j;
        }
    }
    let mut pairs = Pairs::default();
    for (i, &j) in mapping[..a].iter().enumerate() {
        if j == NONE {
            continue;
        }
        let d = if transposed {
            cost[j * a + i]
        } else {
            cost[i * b + j]
        };
        if d < gate {
            pairs.indices[pairs.count] = [i, j];
            pairs.distance[pairs.count] = d;
            pairs.count += 1;
        }
    }
    pairs
}

/// Vote jointly on zoom and translation. Ignore the first and last two
/// bins along either axis, where off-pitch offsets can collapse to one bin.
fn initial(rays: &[Point], dots: &[Point], nominal: f64) -> Option<(Point, f64)> {
    let mut best = 2;
    let mut choice = None;
    for ratio in [0.89, 1., 1.12, 1.255] {
        let scale = nominal * ratio;
        let mut counts = [0u16; 46 * 30];
        for r in rays {
            let x = r[0] * scale;
            let y = r[1] * scale;
            for dot in dots {
                let i = ((dot[0] - x) / 2.35).round_ties_even() as usize;
                let j = ((dot[1] - y) / 2.35).round_ties_even() as usize;
                if (2..44).contains(&i) && (2..28).contains(&j) {
                    counts[j * 46 + i] += 1;
                }
            }
        }
        for (bin, &score) in counts.iter().enumerate() {
            if score > best {
                best = score;
                choice = Some(([(bin % 46) as f64 * 2.35, (bin / 46) as f64 * 2.35], scale));
            }
        }
    }
    choice
}

fn fit(
    feet: &[Point],
    dots: &[Point],
    optics: [f64; 3],
    prior: Option<Pose>,
    velocity: Point,
) -> Option<(Pose, usize)> {
    if feet.len() < 4 || dots.len() < 4 {
        return None;
    }
    let [k, ratio, nominal] = optics;
    let mut scale = prior.map_or(nominal, |p| p[2]);
    let mut lens = k * scale;
    let mut storage = [[0.; 2]; FEET];
    let rays = &mut storage[..feet.len()];
    for (r, &p) in rays.iter_mut().zip(feet) {
        *r = ray(p, lens, ratio);
    }
    let mut pairs = Pairs::default();
    if let Some([x, y, ..]) = prior {
        pairs = align(rays, dots, [x + velocity[0], y + velocity[1]], scale, 3.);
    }
    if pairs.count < 5 || pairs.median() > 1.65 {
        let (centre, zoom) = initial(rays, dots, nominal)?;
        scale = zoom;
        pairs = align(rays, dots, centre, scale, 3.);
    }
    if pairs.count < 4 {
        return None;
    }
    lens = k * scale;
    for (r, &p) in rays.iter_mut().zip(feet) {
        *r = ray(p, lens, ratio);
    }
    let links = &pairs.indices[..pairs.count];
    let mut a = [0.; 2];
    let mut b = [0.; 2];
    for &[i, j] in links {
        for s in 0..2 {
            a[s] += rays[i][s];
            b[s] += dots[j][s];
        }
    }
    for s in 0..2 {
        a[s] /= pairs.count as f64;
        b[s] /= pairs.count as f64;
    }
    let (mut covariance, mut variance) = (0., 0.);
    for &[i, j] in links {
        for s in 0..2 {
            let u = rays[i][s] - a[s];
            covariance += u * (dots[j][s] - b[s]);
            variance += u * u;
        }
    }
    scale = (covariance + 3500. * scale) / (variance + 3500.);
    let centre = [b[0] - a[0] * scale, b[1] - a[1] * scale];
    if !(scale > 0.061
        && scale < 0.147
        && (0.0..=105.).contains(&centre[0])
        && (-1.0..=69.).contains(&centre[1]))
    {
        return None;
    }
    let mut refined = align(rays, dots, centre, scale, 2.1);
    if refined.count < 4 {
        return None;
    }
    let error = refined.median();
    if error > 1.35 {
        return None;
    }
    Some((
        [centre[0], centre[1], scale, error.max(0.22), lens, ratio],
        refined.count,
    ))
}

fn line_update(prior: Pose, lines: &[[i16; 4]]) -> Option<Pose> {
    let mut best = f64::INFINITY;
    let mut delta = 0.;
    for &[x1, y1, x2, y2] in lines {
        let dx = (x2 as f64 - x1 as f64).abs();
        let dy = (y2 as f64 - y1 as f64).abs();
        if dy <= 95. || dx >= 0.48 * dy {
            continue;
        }
        let project =
            |x: i16, y: i16| prior[0] + ray([x as f64, y as f64], prior[4], prior[5])[0] * prior[2];
        let a = project(x1, y1);
        let b = project(x2, y2);
        for axis in [0., 5.5, 16.5, 52.5, 88.5, 99.5, 105.] {
            let d = axis - (a + b) * 0.5;
            let error = d.abs() + (b - a).abs();
            if error < best {
                best = error;
                delta = d;
            }
        }
    }
    if best > 2. {
        return None;
    }
    let mut result = prior;
    result[0] += delta;
    result[3] = (result[3] + 0.45).min(3.);
    Some(result)
}

fn register(
    bodies: &[[[f32; 7]; FEET]],
    radar: &[[[u8; 5]; DOTS]],
    lines: &[[[i16; 4]; LINES]],
    optics: &[[f64; 3]],
    state: &[u8],
    output: &mut [[f32; 6]],
    hits: &mut [i16],
) {
    let mut prior = None;
    let mut velocity = [0.; 2];
    let mut lost = 0;
    for (t, &flags) in state.iter().enumerate() {
        output[t] = [f32::NAN; 6];
        hits[t] = 0;
        if flags & 2 != 0 {
            prior = None;
            velocity = [0.; 2];
            lost = 0;
        }
        if flags & 1 == 0 {
            continue;
        }
        let mut feet = [[0.; 2]; FEET];
        let mut clear = [[0.; 2]; DOTS];
        let mut dim = [[0.; 2]; DOTS];
        let (mut n, mut m, mut low) = (0, 0, 0);
        for p in &bodies[t] {
            if p[3] > 0.40 && p[1] > 55. {
                feet[n] = [p[0] as f64, p[1] as f64];
                n += 1;
            }
        }
        for marker in &radar[t] {
            let q = marker[2].max(marker[3]);
            if q > 107 {
                let xy = [(marker[0] as f64 - 14.) * SX, (marker[1] as f64 - 11.) * SY];
                dim[low] = xy;
                low += 1;
                if q > 165 {
                    clear[m] = xy;
                    m += 1;
                }
            }
        }
        let mut result = fit(&feet[..n], &clear[..m], optics[t], prior, velocity);
        if result.is_none() && n >= 6 && low > m && low >= 6 {
            if let Some((mut pose, count)) =
                fit(&feet[..n], &dim[..low], optics[t], prior, velocity)
            {
                if count >= 5 && pose[3] < 1.05 {
                    pose[3] = pose[3].max(0.85);
                    result = Some((pose, count.min(6)));
                }
            }
        }
        let pose = if let Some((new, count)) = result {
            hits[t] = count as i16;
            for i in 0..2 {
                velocity[i] = prior.map_or(0., |p| (new[i] - p[i]).clamp(-3., 3.));
            }
            lost = 0;
            new
        } else {
            lost += 1;
            if prior.is_none() || lost > 3 {
                prior = None;
                velocity = [0.; 2];
                continue;
            }
            let Some(new) = line_update(prior.unwrap(), &lines[t]) else {
                continue;
            };
            velocity = [0.; 2];
            new
        };
        prior = Some(pose);
        output[t] = pose.map(|x| x as f32);
    }
}

/// Initial camera poses. Unregistered rows contain NaNs and zero hits.
///
/// # Safety
/// Supply distinct contiguous buffers with exactly `n` rows of each type.
#[no_mangle]
pub unsafe extern "C" fn siege_camera_v1(
    bodies: *const [[f32; 7]; FEET],
    radar: *const [[u8; 5]; DOTS],
    lines: *const [[i16; 4]; LINES],
    optics: *const [f64; 3],
    state: *const u8,
    n: usize,
    output: *mut [f32; 6],
    hits: *mut i16,
) -> i32 {
    if !(1..=100_000).contains(&n)
        || bodies.is_null()
        || radar.is_null()
        || lines.is_null()
        || optics.is_null()
        || state.is_null()
        || output.is_null()
        || hits.is_null()
    {
        return 1;
    }
    use std::slice::{from_raw_parts as read, from_raw_parts_mut as write};
    let ok = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| unsafe {
        register(
            read(bodies, n),
            read(radar, n),
            read(lines, n),
            read(optics, n),
            read(state, n),
            write(output, n),
            write(hits, n),
        );
    }));
    if ok.is_ok() {
        0
    } else {
        2
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn assignment_ties_and_reassignment() {
        assert_eq!(&assign(&[2.; 12], 3, 4)[..3], &[0, 1, 2]);
        assert_eq!(&assign(&[1., 2., 4., 1., 9., 8.], 2, 3)[..2], &[1, 0]);
    }

    #[test]
    fn one_dot_can_support_only_one_foot() {
        let feet = [[0., 0.], [0.2, 0.], [11., 11.]];
        let dots = [[0.05, 0.], [11.1, 11.]];
        let a = align(&feet, &dots, [0., 0.], 1., 2.);
        assert_eq!(a.count, 2);
        assert_eq!(&a.indices[..2], &[[0, 0], [2, 1]]);
        let b = align(&dots, &feet, [0., 0.], 1., 2.);
        assert_eq!(b.count, 2);
        assert_eq!(&b.indices[..2], &[[0, 0], [1, 2]]);
    }

    #[test]
    fn fit_recovers_known_pose_even_with_clutter() {
        let feet = [
            [120., 150.],
            [320., 160.],
            [460., 290.],
            [480., 380.],
            [620., 215.],
            [800., 360.],
        ];
        let mut dots = vec![[20., 20.]];
        for foot in feet {
            let d = ray(foot, 0.0145 * 0.0845, 0.43);
            dots.push([45. + d[0] * 0.0845, 34. + d[1] * 0.0845]);
        }
        let (pose, n) = fit(&feet, &dots, [0.0145, 0.43, 0.0845], None, [0.; 2]).unwrap();
        assert_eq!(n, feet.len());
        assert!((pose[0] - 45.).abs() < 1e-6);
        assert!((pose[1] - 34.).abs() < 1e-6);
        assert!((pose[2] - 0.0845).abs() < 1e-6);
    }
}
