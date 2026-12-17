//! Exact, integer-cost multi-path assignment for one anonymous team and shot.
//! A unit of flow is a physical player. A detection is a capacity-one edge.
//! Hidden states let a player leave and re-enter without stealing another
//! player's measurements. A break can never create a measured one-frame jump.

mod camera;
mod fusion;

// One queued key per vertex. A long skip can otherwise queue the same
// detection repeatedly before its much shorter neighbour is visited.
struct Queue {
    keys: Vec<u64>,
    loc: Vec<usize>,
}
impl Queue {
    fn new(capacity: usize) -> Self {
        Self {
            keys: Vec::with_capacity(capacity),
            loc: vec![usize::MAX; capacity],
        }
    }
    fn clear(&mut self) {
        self.keys.clear();
        self.loc.fill(usize::MAX);
    }
    #[inline]
    fn push(&mut self, dist: i32, id: u32) {
        debug_assert!(dist >= 0);
        let key = ((dist as u64) << 32) | id as u64;
        let mut i = self.loc[id as usize];
        if i == usize::MAX {
            i = self.keys.len();
            self.keys.push(key);
        } else {
            debug_assert!(self.keys[i] > key);
        }
        while i > 0 {
            let up = (i - 1) / 4;
            let x = self.keys[up];
            if x <= key {
                break;
            }
            self.keys[i] = x;
            self.loc[x as u32 as usize] = i;
            i = up;
        }
        self.keys[i] = key;
        self.loc[id as usize] = i;
    }
    #[inline]
    fn pop(&mut self) -> Option<(i32, u32)> {
        let key = *self.keys.first()?;
        let last = self.keys.pop().unwrap();
        self.loc[key as u32 as usize] = usize::MAX;
        let n = self.keys.len();
        if n > 0 {
            let mut i = 0;
            while i * 4 + 1 < n {
                let first = i * 4 + 1;
                let mut k = first;
                for child in first + 1..(first + 4).min(n) {
                    if self.keys[child] < self.keys[k] {
                        k = child;
                    }
                }
                let x = self.keys[k];
                if x >= last {
                    break;
                }
                self.keys[i] = x;
                self.loc[x as u32 as usize] = i;
                i = k;
            }
            self.keys[i] = last;
            self.loc[last as u32 as usize] = i;
        }
        Some(((key >> 32) as i32, key as u32))
    }
}

const PLAYERS: usize = 11;
// A disappearance followed by a physically impossible return must consume
// capacity for the entire local recovery horizon. Otherwise the optimizer
// prefers an unconnected flash to keeping a real player through an occlusion.
const HORIZON: usize = 24;
const RESET: usize = HORIZON + 1;
const ENTRY: i32 = 2000;
const EXIT: i32 = 1800;
const STRIDE: usize = 5;
const MISSING: i32 = 1024;
const CONFLICT: i32 = 256;
const BREAK: i32 = 512;

#[derive(Clone, Copy, Debug)]
struct Point {
    x: f32,
    y: f32,
    q: f32,
    pitch: bool,
    kind: i32,
    idx: usize,
    before: Option<(f32, f32)>,
    after: Option<(f32, f32)>,
}

impl Point {
    fn distance(self, p: Point) -> f32 {
        let dx = self.x - p.x;
        let dy = self.y - p.y;
        (dx * dx + dy * dy).sqrt()
    }
    fn neighbour(self, candidates: &[Point], forward: bool) -> (f32, Option<(f32, f32)>) {
        let (mut best, mut alt, mut pos) = (3.3, 3.3, None);
        for &p in candidates {
            let d = self.distance(p) + 0.4 * (1. - p.q);
            if d < best {
                alt = best;
                best = d;
                let k = if forward { 1. } else { -1. };
                pos = Some((k * (p.x - self.x), k * (p.y - self.y)));
            } else if d < alt {
                alt = d;
            }
        }
        let support = (1. - best / 3.3).max(0.);
        (
            support,
            if best < 2.1 && alt > best + 0.7 {
                pos
            } else {
                None
            },
        )
    }
}

fn candidates(grid: &[f32], ticks: usize, width: usize, side: i32) -> Vec<Vec<Point>> {
    let mut raw = Vec::with_capacity(ticks);
    for row in grid.chunks_exact(STRIDE * width) {
        let mut group = Vec::with_capacity(20);
        for (i, p) in row.chunks_exact(STRIDE).enumerate() {
            let exterior = p[3] == 4.
                && p[4] == 4.
                && (-5.0..=110.).contains(&p[0])
                && (-6.0..=74.).contains(&p[1]);
            if !(0.32..=1.001).contains(&p[2])
                || (!exterior
                    && (!(-1.5..=106.5).contains(&p[0]) || !(-1.5..=69.5).contains(&p[1])))
                || !(p[3] == 1. || p[3] == 4.)
            {
                continue;
            }
            group.push(Point {
                x: p[0],
                y: p[1],
                q: p[2],
                pitch: p[3] == 4.,
                kind: p[4] as i32,
                idx: i,
                before: None,
                after: None,
            });
        }
        raw.push(group);
    }
    let mut result = Vec::with_capacity(ticks);
    for (t, row) in raw.iter().enumerate() {
        let left = if t == 0 {
            &[][..]
        } else {
            raw[t - 1].as_slice()
        };
        let right = if t + 1 == ticks {
            &[][..]
        } else {
            raw[t + 1].as_slice()
        };
        let mut group = Vec::with_capacity(row.len());
        for &pt in row {
            let (a, before) = pt.neighbour(left, false);
            let (b, after) = pt.neighbour(right, true);
            let mismatch = pt.kind == 1 - side;
            let q = (0.69 * pt.q + 0.155 * (a + b) + if pt.pitch { 0.05 } else { 0. }
                - if mismatch { 0.26 } else { 0. })
            .clamp(0., 1.);
            if q >= 0.48 && (a + b > 0.08 || pt.q > 0.89 || ticks < 3) {
                group.push(Point {
                    q,
                    before,
                    after,
                    ..pt
                });
            }
        }
        group.sort_by(|a, b| b.q.total_cmp(&a.q).then(a.idx.cmp(&b.idx)));
        let mut kept: Vec<Point> = Vec::with_capacity(15);
        for p in group {
            // Different versions of a radar glyph and a foot measurement
            // can be separated by one or two HUD pixels.
            if kept
                .iter()
                .any(|&a| p.distance(a) < if p.pitch && a.pitch { 0.48 } else { 1.15 })
            {
                continue;
            }
            kept.push(p);
            if kept.len() == 15 {
                break;
            }
        }
        kept.sort_by(|a, b| {
            a.x.total_cmp(&b.x)
                .then(a.y.total_cmp(&b.y))
                .then(a.idx.cmp(&b.idx))
        });
        result.push(kept);
    }
    result
}

// At most 12000 * (15*2 + 1) + 1 vertices. The top bit records whether
// the unit edge has already been used, or a predecessor is a reverse edge.
const TAKEN: u32 = 1 << 31;

#[derive(Clone, Copy)]
struct Edge {
    to: u32,
    cost: i32,
}

#[derive(Clone, Copy)]
struct Back {
    to: u32,
    index: u32,
    cost: i32,
}

#[derive(Clone, Default)]
struct Node {
    edges: Vec<Edge>,
    back: Vec<Back>,
}

struct Flow(Vec<Node>);

impl Flow {
    fn connect(&mut self, a: usize, b: usize, capacity: i32, cost: i32) {
        debug_assert!(capacity == 1 || (capacity == PLAYERS as i32 && b == a + 1));
        self.0[a].edges.push(Edge { to: b as u32, cost });
    }

    fn send(&mut self, sink: usize) {
        let mut potential = vec![0i32; self.0.len()];
        let mut distance = vec![0i32; self.0.len()];
        let mut previous = vec![(0u32, 0u32); self.0.len()];
        let mut heap = Queue::new(self.0.len());
        // Only a used edge has reverse residual capacity. Materialise the
        // small occupied subgraph instead of millions of empty reverse edges.
        // Reduced costs stay nonnegative after each potential update.
        for _ in 0..PLAYERS {
            distance.fill(i32::MAX);
            distance[0] = 0;
            heap.clear();
            heap.push(0, 0);
            while let Some((d, id)) = heap.pop() {
                let u = id as usize;
                if distance[u] != d {
                    continue;
                }
                if u == sink {
                    break;
                }
                let base = d + potential[u];
                let node = &self.0[u];
                for (idx, e) in node.edges.iter().enumerate() {
                    if e.to & TAKEN != 0 {
                        continue;
                    }
                    let v = e.to as usize;
                    let new = base + e.cost - potential[v];
                    if new < distance[v] {
                        distance[v] = new;
                        previous[v] = (id, idx as u32);
                        heap.push(new, e.to);
                    }
                }
                for (idx, e) in node.back.iter().enumerate() {
                    let v = e.to as usize;
                    let new = base + e.cost - potential[v];
                    if new < distance[v] {
                        distance[v] = new;
                        previous[v] = (id, idx as u32 | TAKEN);
                        heap.push(new, e.to);
                    }
                }
            }
            let limit = distance[sink];
            assert!(limit < i32::MAX);
            for (p, &d) in potential.iter_mut().zip(&distance) {
                *p += d.min(limit);
            }
            let mut v = sink;
            while v != 0 {
                let (id, edge) = previous[v];
                let u = id as usize;
                if edge & TAKEN == 0 {
                    let e = &mut self.0[u].edges[edge as usize];
                    let cost = -e.cost;
                    // The hidden-state spine can carry all eleven players.
                    // It cannot saturate before the final augmentation.
                    if u >= sink || v != u + 1 {
                        e.to |= TAKEN;
                    }
                    self.0[v].back.push(Back {
                        to: id,
                        index: edge,
                        cost,
                    });
                } else {
                    let e = self.0[u].back.swap_remove((edge & !TAKEN) as usize);
                    self.0[v].edges[e.index as usize].to &= !TAKEN;
                }
                v = u;
            }
        }
    }
}

fn motion(a: Point, b: Point, dt: usize) -> Option<i32> {
    let step = dt as f32;
    let dist = a.distance(b);
    if dist > (2.96 * step).min(1.70 * step + 1.29) {
        return None;
    }
    let dx = (b.x - a.x) / step;
    let dy = (b.y - a.y) / step;
    let mut residual = 0.;
    let mut n = 0.;
    for (vx, vy) in [a.before, b.after].into_iter().flatten() {
        residual += ((vx - dx).powi(2) + (vy - dy).powi(2)).min(6.);
        n += 1.;
    }
    let continuity = if n > 0. { residual / n } else { 0.65 };
    let cost = 54. * dist
        + 27. * dist * dist / step
        + 85. * continuity
        + if dt == 1 {
            0.
        } else {
            155. + (step - 1.) * 39.
        };
    Some((cost.round() as i32) + (dt as i32 - 1) * MISSING)
}

fn graph(rows: &[Vec<Point>], offsets: &[usize]) -> Vec<i32> {
    let ticks = rows.len();
    let count = *offsets.last().unwrap();
    // Hubs 0..=ticks form a time-ordered track for someone fully obscured.
    // The remaining nodes are paired detection inputs and outputs.
    let first = ticks + 1;
    let mut net = Flow(vec![Node::default(); first + count * 2]);
    for (t, row) in rows.iter().enumerate() {
        net.connect(t, t + 1, PLAYERS as i32, MISSING);
        for (i, &p) in row.iter().enumerate() {
            let u = first + 2 * (offsets[t] + i);
            let v = u + 1;
            net.0[v].edges.reserve(3 * HORIZON + 2);
            let isolation = if p.before.is_none() && p.after.is_none() {
                48
            } else {
                0
            };
            net.connect(t, u, 1, if t == 0 { 0 } else { ENTRY });
            net.connect(u, v, 1, ((1. - p.q) * 880.).round() as i32 + isolation);
            let end = ticks.min(t + RESET);
            let exit = if end == ticks { 0 } else { EXIT };
            net.connect(v, end, 1, exit + (end - t - 1) as i32 * MISSING);
            // Detailed links across missed measurements compete with a
            // complete break. Far links which cost more than the break
            // cannot improve the solution.
            for dt in 1..=HORIZON.min(ticks - t - 1) {
                let mut best = [(i32::MAX, 0usize); 3];
                for (j, &q) in rows[t + dt].iter().enumerate() {
                    if let Some(cost) = motion(p, q, dt) {
                        if cost >= (dt - 1) as i32 * MISSING + ENTRY + EXIT {
                            continue;
                        }
                        let item = (cost, first + 2 * (offsets[t + dt] + j));
                        if dt == 1 {
                            net.connect(v, item.1, 1, item.0);
                        } else if item < best[2] {
                            best[2] = item;
                            if best[2] < best[1] {
                                best.swap(2, 1);
                            }
                            if best[1] < best[0] {
                                best.swap(1, 0);
                            }
                        }
                    }
                }
                for &(cost, to) in &best {
                    if cost != i32::MAX {
                        net.connect(v, to, 1, cost);
                    }
                }
            }
        }
    }
    net.send(ticks);
    // Negative two means unused, negative one starts a distinct tracklet.
    let mut predecessor = vec![-2i32; count];
    for i in 0..count {
        let u = first + 2 * i;
        let v = u + 1;
        if !net.0[u].edges.iter().any(|e| e.to == (v as u32 | TAKEN)) {
            continue;
        }
        if predecessor[i] == -2 {
            predecessor[i] = -1;
        }
        for e in &net.0[v].edges {
            let to = (e.to & !TAKEN) as usize;
            if e.to & TAKEN != 0 && to > v {
                predecessor[(to - first) / 2] = i as i32;
            }
        }
    }
    predecessor
}

fn solve(grid: &[f32], ticks: usize, width: usize, side: i32, result: &mut [i32]) {
    result.fill(-1);
    let rows = candidates(grid, ticks, width, side);
    let mut offsets = vec![0usize];
    for row in &rows {
        offsets.push(offsets.last().unwrap() + row.len());
    }
    let pred = graph(&rows, &offsets);
    let mut next = vec![None; pred.len()];
    let mut times = vec![0usize; pred.len()];
    for (t, row) in rows.iter().enumerate() {
        for i in offsets[t]..offsets[t] + row.len() {
            times[i] = t;
            if pred[i] >= 0 {
                next[pred[i] as usize] = Some(i);
            }
        }
    }
    let mut slot = vec![PLAYERS; pred.len()];
    let mut last: [Option<(Point, usize)>; PLAYERS] = [None; PLAYERS];
    let mut free = [0usize; PLAYERS];
    for (t, row) in rows.iter().enumerate() {
        let mut starts = Vec::new();
        for (i, p) in row.iter().enumerate() {
            let u = offsets[t] + i;
            match pred[u] {
                -2 => continue,
                -1 => starts.push((u, p)),
                k => slot[u] = slot[k as usize],
            }
        }
        // Give each new chain an unused slot. If several chains reappear
        // together, attach the closest physically plausible endpoints first.
        // Every restart invalidates identity even when both positions agree.
        let mut options = Vec::new();
        for &(u, p) in &starts {
            for j in 0..PLAYERS {
                if free[j] > t {
                    continue;
                }
                let distance = match last[j] {
                    Some((z, s)) => {
                        let dt = t - s;
                        let d = p.distance(z);
                        if d > (2.96 * dt as f32).min(1.70 * dt as f32 + 1.29) {
                            200. + d
                        } else {
                            d / (dt as f32).sqrt() + 0.05 * (dt as f32).min(20.)
                        }
                    }
                    None => 23.,
                };
                options.push(((distance * 1000.).round() as i32, u, j));
            }
        }
        options.sort_unstable();
        for (_, u, j) in options {
            if slot[u] == PLAYERS && free[j] <= t {
                slot[u] = j;
                free[j] = t + 1;
            }
        }
        for (index, &p) in row.iter().enumerate() {
            let u = offsets[t] + index;
            if pred[u] == -2 {
                continue;
            }
            let j = slot[u];
            assert!(j < PLAYERS);
            let mut value = p.idx as i32;
            if let Some((a, s)) = last[j] {
                if pred[u] == -1 {
                    value |= BREAK | CONFLICT;
                } else {
                    let dt = t - s;
                    let dist = p.distance(a);
                    let competitor = row.iter().enumerate().any(|(i, &b)| {
                        i != index && (b.distance(a) - dist).abs() < 0.65 && b.distance(p) < 3.7
                    });
                    let alternate = rows[s].iter().enumerate().any(|(i, &b)| {
                        offsets[s] + i != pred[u] as usize
                            && (b.distance(p) - dist).abs() < 0.65
                            && b.distance(a) < 3.7
                    });
                    if competitor || alternate || dt > 5 {
                        value |= CONFLICT;
                    }
                }
            }
            assert_eq!(result[t * PLAYERS + j], -1);
            result[t * PLAYERS + j] = value;
            last[j] = Some((p, t));
            free[j] = next[u].map_or(t + RESET, |k| times[k] + 1);
        }
    }
}

/// Assign a contiguous live shot for a single anonymous side.
///
/// # Safety
/// Caller supplies separate contiguous float32 and int32 arrays containing
/// ticks * width * 5 and ticks * 11 entries, valid until this function returns.
#[no_mangle]
pub unsafe extern "C" fn siege_assign_v1(
    grid: *const f32,
    ticks: usize,
    width: usize,
    side: i32,
    result: *mut i32,
) -> i32 {
    if grid.is_null()
        || result.is_null()
        || !(1..=12_000).contains(&ticks)
        || !(1..=96).contains(&width)
        || !(0..=1).contains(&side)
    {
        return 1;
    }
    let input = unsafe { std::slice::from_raw_parts(grid, ticks * width * STRIDE) };
    let out = unsafe { std::slice::from_raw_parts_mut(result, ticks * PLAYERS) };
    if std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        solve(input, ticks, width, side, out)
    }))
    .is_ok()
    {
        0
    } else {
        2
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn decrease_key_keeps_deterministic_vertex_order() {
        let mut q = Queue::new(40);
        for id in (0..40).rev() {
            q.push(99, id);
        }
        for id in (0..40).rev() {
            q.push((id % 4) as i32, id);
        }
        for group in 0..4 {
            for id in (group..40).step_by(4) {
                assert_eq!(q.pop(), Some((group as i32, id)));
            }
        }
        assert_eq!(q.pop(), None);
        q.push(8, 11);
        q.clear();
        q.push(10, 11);
        assert_eq!(q.pop(), Some((10, 11)));
        assert_eq!(q.pop(), None);
    }

    #[test]
    fn cheaper_pair_can_cancel_first_augmentation() {
        let mut net = Flow(vec![Node::default(); 6]);
        net.connect(0, 1, PLAYERS as i32, 100);
        for (u, v, cost) in [
            (0, 2, 0),
            (0, 3, 0),
            (2, 4, 0),
            (2, 5, 2),
            (3, 4, 1),
            (3, 5, 99),
            (4, 1, 0),
            (5, 1, 0),
        ] {
            net.connect(u, v, 1, cost);
        }
        net.send(1);
        // The first shortest path is 2 -> 4. The optimum requires undoing
        // that edge and using both 2 -> 5 and 3 -> 4 instead.
        assert_eq!(net.0[2].edges[0].to, 4);
        assert_eq!(net.0[2].edges[1].to, 5 | TAKEN);
        assert_eq!(net.0[3].edges[0].to, 4 | TAKEN);
        assert_eq!(net.0[3].edges[1].to, 5);
        assert_eq!(net.0[4].back.len(), 1);
        assert_eq!(net.0[4].back[0].to, 3);
    }

    fn sample(n: usize) -> Vec<f32> {
        let mut a = vec![0.; n * PLAYERS * STRIDE];
        for t in 0..n {
            for k in 0..PLAYERS {
                let i = (t * PLAYERS + (k + 3 * t) % PLAYERS) * STRIDE;
                a[i..i + STRIDE].copy_from_slice(&[
                    4. + k as f32 * 8. + t as f32 * 0.08,
                    34.,
                    0.96,
                    4.,
                    0.,
                ]);
            }
        }
        a
    }
    #[test]
    fn late_gap_does_not_take_a_stationary_teammate() {
        let n = 90;
        let mut a = sample(n);
        for t in 20..39 {
            a[(t * PLAYERS + (4 + 3 * t) % PLAYERS) * STRIDE + 2] = 0.;
        }
        let mut out = vec![0; n * PLAYERS];
        solve(&a, n, PLAYERS, 0, &mut out);
        for t in 0..n {
            for j in 0..PLAYERS {
                let k = out[t * PLAYERS + j];
                if j == 4 && (20..39).contains(&t) {
                    assert_eq!(k, -1);
                } else {
                    assert!(k >= 0);
                    assert_eq!((k as usize) & 255, (j + 3 * t) % PLAYERS);
                }
            }
        }
        assert_ne!(out[39 * PLAYERS + 4] & CONFLICT, 0);
        assert_eq!(out[39 * PLAYERS + 4] & BREAK, 0);
    }
    #[test]
    fn capacity_one_and_no_teleports() {
        let n = 55;
        let mut a = sample(n);
        for t in 0..n {
            let i = (t * PLAYERS + (2 + 3 * t) % PLAYERS) * STRIDE;
            if (12..30).contains(&t) {
                a[i + 1] = 12.;
            }
            if (33..40).contains(&t) {
                a[i] = a[(t * PLAYERS + (1 + 3 * t) % PLAYERS) * STRIDE];
            }
        }
        let mut r = vec![0; n * PLAYERS];
        solve(&a, n, PLAYERS, 0, &mut r);
        for t in 0..n {
            let mut seen = [false; PLAYERS];
            for j in 0..PLAYERS {
                let k = r[t * PLAYERS + j];
                if k < 0 {
                    continue;
                }
                let b = (k & 255) as usize;
                assert!(!seen[b]);
                seen[b] = true;
                if t == 0 || r[(t - 1) * PLAYERS + j] < 0 {
                    continue;
                }
                let u = ((t - 1) * PLAYERS + (r[(t - 1) * PLAYERS + j] & 255) as usize) * STRIDE;
                let v = (t * PLAYERS + b) * STRIDE;
                assert!((a[v] - a[u]).hypot(a[v + 1] - a[u + 1]) <= 2.96);
            }
        }
    }
    #[test]
    fn empty_shot_cannot_emit_a_player() {
        let mut out = vec![0; 220];
        solve(&vec![0.; 20 * 55], 20, 11, 0, &mut out);
        assert!(out.iter().all(|&x| x == -1));
    }
    #[test]
    fn outside_player_requires_the_verified_camera_kind() {
        let n = 12;
        let mut values = [102.5, 72., 0.91, 4., 4.].repeat(n);
        let mut out = vec![-1; n * PLAYERS];
        solve(&values, n, 1, 1, &mut out);
        assert_eq!(out.iter().filter(|v| **v >= 0).count(), n);
        for (src, kind) in [(1., 4.), (4., 3.), (1., -1.)] {
            for p in values.chunks_exact_mut(STRIDE) {
                p[3] = src;
                p[4] = kind;
            }
            solve(&values, n, 1, 1, &mut out);
            assert!(out.iter().all(|&v| v == -1));
        }
    }
}
