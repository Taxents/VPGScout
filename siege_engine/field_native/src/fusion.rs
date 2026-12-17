//! One-to-one camera and HUD fusion. Keep the original order within each
//! team so the downstream graph breaks ties identically on both paths.

use super::camera::assign;

const FEET: usize = 32;
const DOTS: usize = 48;
const MAX: usize = FEET + DOTS;
const DISPUTED: f64 = 3.;
type Row = [f64; 5];

#[derive(Clone, Copy, Default)]
struct Body {
    x: f64,
    y: f64,
    quality: f32,
    side: i8,
    kit: i8,
    marked: bool,
    strong: bool,
    prefer: bool,
    duel: bool,
    extra: bool,
}

fn fuse(
    foot: &[[f32; 2]; FEET],
    confidence: &[f32; FEET],
    labels: &[[i8; 7]; FEET],
    radar: &[[u8; 5]; DOTS],
    protected: &[u8; DOTS],
    out: &mut [Row; MAX],
) -> [u8; 2] {
    let mut dots = [[0.; 5]; MAX];
    let mut team = [0i8; MAX];
    let mut keeper = [false; DOTS];
    let mut n = 0;
    for (i, p) in radar.iter().enumerate() {
        let q = p[2].max(p[3]);
        if q <= 127 {
            continue;
        }
        dots[n] = [
            (p[0] as f64 - 14.) * (105. / 194.),
            (p[1] as f64 - 11.) * (68. / 106.),
            q as f64 / 255.,
            1.,
            -1.,
        ];
        team[n] = i8::from(p[3] > p[2]);
        keeper[n] = protected[i] != 0;
        n += 1;
    }
    let mut bodies = [Body::default(); FEET];
    let mut m = 0;
    for (i, &[good, side, kit, marked, strong, prefer, duel]) in labels.iter().enumerate() {
        if good == 0 {
            continue;
        }
        let quality = confidence[i];
        bodies[m] = Body {
            x: foot[i][0] as f64,
            y: foot[i][1] as f64,
            quality,
            side,
            kit,
            marked: marked != 0,
            strong: strong != 0,
            prefer: prefer != 0,
            duel: duel != 0,
            extra: side >= 0 && (quality > 0.55 || (quality > 0.40 && marked != 0)),
        };
        m += 1;
    }
    let bodies = &mut bodies[..m];
    let mut dist = [[0.; FEET]; DOTS];
    let mut near_foot = [0u8; DOTS];
    let mut near_dot = [0u8; FEET];
    let mut solitary = [0u8; DOTS];
    let mut protected = [[false; FEET]; DOTS];
    for i in 0..n {
        for (k, b) in bodies.iter().enumerate() {
            let dx = dots[i][0] - b.x;
            let dy = dots[i][1] - b.y;
            let d = (dx * dx + dy * dy).sqrt();
            dist[i][k] = d;
            near_foot[i] += u8::from(d < 1.8);
            near_dot[k] += u8::from(d < 1.95);
            solitary[i] += u8::from(d < 1.65);
        }
    }
    // Rectangular assignment of compatible observations. Isolated repeated
    // box evidence is allowed to contradict a shirt, never to bind an account.
    let mut cost = [8.; DOTS * FEET];
    let mut free = [true; DOTS];
    for i in 0..n {
        for (k, b) in bodies.iter().enumerate() {
            let d = dist[i][k];
            let conflict = b.side >= 0 && b.side != team[i];
            let safe = keeper[i] && conflict && d < 1.6 && near_foot[i] == 1 && near_dot[k] == 1;
            protected[i][k] = safe;
            if d <= 2.1 && (!conflict || safe) {
                let id = if n > m { k * n + i } else { i * m + k };
                cost[id] = d + 0.26 * (1. - dots[i][2]) + (0.24 * (1. - b.quality)) as f64;
            }
        }
    }
    let mapping = assign(&cost, n.min(m), n.max(m));
    for (row, &col) in mapping[..n.min(m)].iter().enumerate() {
        if cost[row * n.max(m) + col] >= 8. {
            continue;
        }
        let (i, k) = if n > m { (col, row) } else { (row, col) };
        let b = &mut bodies[k];
        b.extra = false;
        free[i] = false;
        let kind = if protected[i][k] {
            DISPUTED
        } else {
            b.kit as f64
        };
        dots[i] = [b.x, b.y, dots[i][2].max(b.quality as f64), 4., kind];
    }
    let source_team = team;
    let mut count = n;
    for (k, b) in bodies.iter().enumerate() {
        if !b.extra {
            continue;
        }
        let (mut closest, mut close, mut ally, mut duplicate) = (0, 0, false, false);
        for i in 0..n {
            let d = dist[i][k];
            let same = source_team[i] == b.side;
            if d < 1.15 {
                closest = i;
                close += 1;
            }
            ally |= same && d < 1.9;
            duplicate |= (same && d < 1.2) || (d < 0.65 && (!b.marked || free[i]));
        }
        let mut disputed = false;
        if (b.strong || b.prefer || b.duel)
            && close == 1
            && !ally
            && free[closest]
            && solitary[closest] == 1
        {
            dots[closest][4] = DISPUTED;
            if b.prefer {
                dots[closest] = [b.x, b.y, b.quality as f64, 4., DISPUTED];
                team[closest] = b.side;
            }
            if !b.duel {
                continue;
            }
            disputed = true;
        }
        if !disputed && duplicate {
            continue;
        }
        let q = ((b.quality * 0.92) as f64 + if b.marked { 0.10 } else { 0. }).min(0.98);
        dots[count] = [
            b.x,
            b.y,
            q,
            4.,
            if disputed { DISPUTED } else { b.kit as f64 },
        ];
        team[count] = b.side;
        count += 1;
    }
    let mut used = 0;
    let mut lengths = [0; 2];
    for side in 0..2 {
        for i in 0..count {
            if team[i] == side as i8 {
                out[used] = dots[i];
                used += 1;
                lengths[side] += 1;
            }
        }
    }
    lengths
}

/// Fuse typed camera detections with HUD dots in the same row.
///
/// # Safety
/// Supply distinct contiguous buffers with exactly `n` rows of each type.
#[no_mangle]
pub unsafe extern "C" fn siege_fuse_v1(
    feet: *const [[f32; 2]; FEET],
    confidence: *const [f32; FEET],
    labels: *const [[i8; 7]; FEET],
    radar: *const [[u8; 5]; DOTS],
    protected: *const [u8; DOTS],
    n: usize,
    output: *mut [Row; MAX],
    lengths: *mut [u8; 2],
) -> i32 {
    if !(1..=100_000).contains(&n)
        || feet.is_null()
        || confidence.is_null()
        || labels.is_null()
        || radar.is_null()
        || protected.is_null()
        || output.is_null()
        || lengths.is_null()
    {
        return 1;
    }
    let ok = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| unsafe {
        for i in 0..n {
            *lengths.add(i) = fuse(
                &*feet.add(i),
                &*confidence.add(i),
                &*labels.add(i),
                &*radar.add(i),
                &*protected.add(i),
                &mut *output.add(i),
            );
        }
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
    fn single_conflicting_peak_and_foot_cannot_make_two_people() {
        let mut labels = [[0; 7]; FEET];
        labels[0] = [1, 1, 1, 0, 1, 1, 0];
        let mut radar = [[0; 5]; DOTS];
        radar[0] = [111, 64, 251, 0, 0];
        let mut out = [[0.; 5]; MAX];
        let mut protected = [0; DOTS];
        let foot = [[52.5, 34.]; FEET];
        let q = [0.89; FEET];
        let lengths = fuse(&foot, &q, &labels, &radar, &protected, &mut out);
        assert_eq!(lengths, [0, 1]);
        assert_eq!(out[0][4], DISPUTED);
        protected[0] = 1;
        let lengths = fuse(&foot, &q, &labels, &radar, &protected, &mut out);
        assert_eq!(lengths, [1, 0]);
        assert_eq!(out[0][4], DISPUTED);
    }
}
