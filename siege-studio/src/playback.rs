//! Display-only interpolation. Stats, labels, hulls and events retain the original tracks.
use crate::runs::TrackFrame;
use std::collections::HashMap;

#[derive(Clone, Copy, Debug)]
pub struct Dot {
    id: i32,
    next_id: i32,
    pub x: f32,
    pub y: f32,
    pub keeper: bool,
    pub opacity: f32,
    pub estimate: bool,
}

impl Dot {
    fn distance(self, other: Self) -> f32 {
        (self.x - other.x).hypot(self.y - other.y)
    }
    fn mix(self, other: Self, u: f32) -> Self {
        Self {
            x: self.x + (other.x - self.x) * u,
            y: self.y + (other.y - self.y) * u,
            opacity: self.opacity + (other.opacity - self.opacity) * u,
            ..self
        }
    }
}

pub type Layer = [Vec<Dot>; 2];

fn continuous(f: &[TrackFrame], i: usize) -> bool {
    if i == 0 || f[i].cut || !f[i].visible || !f[i - 1].visible {
        return false;
    }
    let dt = f[i].t - f[i - 1].t;
    dt > 0. && dt <= 0.36
}

fn neighbor(row: &[Dot], d: Dot, dt: f64, forward: bool) -> Option<Dot> {
    if d.id < 0 {
        return None;
    }
    let mut hits = row.iter().filter(|q| {
        if forward {
            q.id == d.next_id
        } else {
            q.next_id == d.id
        }
    });
    let p = *hits.next()?;
    (hits.next().is_none() && d.distance(p) <= 1.1 + 12. * dt as f32).then_some(p)
}

#[derive(serde::Deserialize)]
pub struct Cache {
    schema: u32,
    source_crc: u32,
    run: String,
    side: usize,
    count: usize,
    cuts: Vec<usize>,
    spans: Vec<Span>,
    #[serde(default)]
    anonymous: Vec<(usize, Span)>,
    #[serde(default)]
    joint: Vec<Joint>,
    #[serde(default)]
    balls: Vec<(usize, [f32; 2])>,
    #[serde(default)]
    ball_stops: Vec<usize>,
}

#[derive(serde::Deserialize)]
struct Joint {
    first: Option<i32>,
    last: Option<i32>,
    start: usize,
    points: Vec<[f32; 2]>,
    agreement: Vec<usize>,
    #[serde(default)]
    follow: Option<[f32; 2]>,
    #[serde(default)]
    camera_pair: Option<i32>,
}

#[derive(serde::Deserialize)]
struct Span {
    id: i32,
    #[serde(default)]
    end_id: Option<i32>,
    start: usize,
    points: Vec<[f32; 2]>,
    replaced: Vec<usize>,
}

pub fn load_cache(
    root: &std::path::Path,
    run: &str,
    crc: u32,
    frames: &mut [TrackFrame],
) -> Option<Cache> {
    if std::path::Path::new(run).file_name()?.to_str()? != run {
        return None;
    }
    let local = root.join(run).join("playback.json");
    let path = if local.is_file() {
        local
    } else {
        root.parent()?
            .join("playback-cache")
            .join(format!("{run}.json"))
    };
    if path.metadata().ok()?.len() > 8 * 1024 * 1024 {
        return None;
    }
    let cache: Cache = serde_json::from_slice(&std::fs::read(path).ok()?).ok()?;
    if cache.schema != 1
        || cache.run != run
        || cache.count != frames.len()
        || cache.side > 1
        || cache.source_crc != crc
        || cache.cuts.iter().any(|&i| i >= frames.len())
        || cache.anonymous.len() > frames.len() * 22
        || cache.spans.len() > frames.len() * 11
        || cache.joint.len() > frames.len() * 11
    {
        return None;
    }
    for &i in &cache.cuts {
        frames[i].cut = true;
    }
    Some(cache)
}

// A joint path may finish (or start) on a corroborated camera/HUD
// observation at a live passage boundary. No extrapolation or raw edits.
fn apply_joint(
    f: &[TrackFrame],
    layers: &mut [Layer],
    side: usize,
    s: &Joint,
    life: &HashMap<i32, (usize, usize)>,
    names: &HashMap<i32, Option<&str>>,
) -> bool {
    let a = s.start;
    if !(4..=91).contains(&s.points.len()) || a >= f.len() || s.points.len() > f.len() - a {
        return false;
    }
    let b = a + s.points.len() - 1;
    let Some(id) = s.first.or(s.last) else {
        return false;
    };
    if id < 0
        || s.agreement.len() < 2
        || s.agreement.len() > s.points.len()
        || s.agreement
            .windows(2)
            .any(|w| w[0] >= w[1] || w[1] - w[0] > 27)
        || s.agreement.iter().any(|&i| i < a || i > b)
        || s.agreement[0] - a > 27
        || b - s.agreement[s.agreement.len() - 1] > 27
        || s.first.is_none() && s.agreement[0] != a
        || s.last.is_none() && s.agreement.last() != Some(&b)
    {
        return false;
    }
    let mut name = None;
    for (edge, key) in [(a, s.first), (b, s.last)] {
        let Some(k) = key else {
            continue;
        };
        let Some(&(lo, hi)) = life.get(&k) else {
            return false;
        };
        if k < 0 || (edge == a && hi != a) || (edge == b && lo != b) {
            return false;
        }
        if let Some(identity) = names.get(&k) {
            if identity.is_none() || name.is_some() && name != *identity {
                return false;
            }
            name = *identity;
        }
        let [x, y] = s.points[edge - a];
        let mut dots = layers[edge][side].iter().filter(|p| p.id == k);
        let Some(dot) = dots.next() else {
            return false;
        };
        if dots.next().is_some()
            || dot.estimate
            || dot.keeper
            || dot.next_id != k
            || (dot.x - x).hypot(dot.y - y) >= 0.02
        {
            return false;
        }
    }
    let lo = a + usize::from(s.first.is_some());
    let hi = b - usize::from(s.last.is_some());
    // An existing fragment must be wholly confined to this interval and
    // corroborated at every sighting. Preserve its measured coordinates.
    // A one-sample continuation is valid only between measured sightings
    // of the same returning player. Check the original anonymous coordinate
    // against both the radar estimate and linear motion between sightings.
    let follow = (|| {
        let [x, y] = s.follow?;
        let (first, last) = (s.first?, s.last?);
        if b + 2 >= f.len() || !continuous(f, b + 1) || !continuous(f, b + 2)
            || names.get(&first)?.is_none() || names.get(&first) != names.get(&last)
            || !x.is_finite() || !y.is_finite()
        {
            return None;
        }
        let anchor = |i: usize| {
            let mut hits = layers[i][side].iter().filter(|p| p.id == last);
            let d = *hits.next()?;
            (hits.next().is_none() && !d.estimate && !d.keeper && d.next_id == last).then_some(d)
        };
        let left = anchor(b)?;
        let right = anchor(b + 2)?;
        let mid = left.mix(right, 0.5);
        let row = &layers[b + 1][side];
        let mut hits = row.iter().enumerate().filter(|(_, p)| p.distance(mid) < 1.6);
        let (j, p) = hits.next()?;
        let &(start, end) = life.get(&p.id)?;
        if hits.next().is_some() || start < lo || start > hi || end != b + 1
            || p.id < 0 || p.estimate || p.keeper || p.next_id != p.id || names.contains_key(&p.id)
            || layers[b][side].iter().any(|q| q.id == p.id)
            || p.distance(mid) > 0.85 || (p.x-x).hypot(p.y-y) > 0.85
            || p.distance(left) > 2.4 || p.distance(right) > 2.4
            || row.iter().enumerate().any(|(h,q)| h != j && (q.id == last || q.next_id == last || q.distance(*p) < 1.6))
        {
            return None;
        }
        Some((p.id, j, Dot { id: last, next_id: last, estimate: true, ..*p }))
    })();
    let mut fragments: HashMap<i32, (usize, usize, bool)> = HashMap::new();
    for i in lo..=hi {
        let [x, y] = s.points[i - a];
        for p in &layers[i][side] {
            if p.id == id || p.next_id == id || Some(p.id) == s.last || Some(p.next_id) == s.last {
                return false;
            }
            let Some(&(first, last)) = life.get(&p.id) else {
                continue;
            };
            if first < lo || (last > hi && follow.map(|v| v.0) != Some(p.id)) || p.id < 0 || names.contains_key(&p.id) {
                continue;
            }
            let entry = fragments.entry(p.id).or_default();
            let dist = (p.x - x).hypot(p.y - y);
            entry.0 += 1;
            entry.1 += usize::from(dist < 1.);
            entry.2 |= dist >= 2. || p.estimate || p.keeper || p.next_id != p.id;
        }
    }
    // A short body track under the ball icon can retain its exact coordinates
    // only when the exported camera pair is confined to this named gap.
    let pair = s.camera_pair.filter(|key| {
        let (Some(first), Some(last)) = (s.first, s.last) else { return false; };
        let Some(&(l,r)) = life.get(key) else { return false; };
        *key >= 0 && !names.contains_key(key) && name.is_some()
            && names.get(&first) == names.get(&last) && s.follow.is_none()
            && s.agreement.len() >= 3 && b-a <= 15 && l >= lo && r <= hi && r == l+1
            && matches!(fragments.get(key), Some(&(2, 2, false)))
            && (l..=r).all(|i| {
                let [x,y] = s.points[i-a];
                layers[i][side].iter().any(|p| p.id == *key && (p.x-x).hypot(p.y-y) < 0.6)
            })
    });
    let mut pending = Vec::new();
    let mut prev: Option<Dot> = None;
    for i in a..=b {
        if i > a && !continuous(f, i) || !f[i].visible {
            return false;
        }
        let [x, y] = s.points[i - a];
        if !(0.0..=105.0).contains(&x) || !(0.0..=68.0).contains(&y) {
            return false;
        }
        let mut dot = Dot {
            id,
            next_id: if i + 1 == b { s.last.unwrap_or(id) } else { id },
            x,
            y,
            estimate: true,
            opacity: 1.,
            keeper: false,
        };
        if (lo..=hi).contains(&i) {
            let row = &layers[i][side];
            let mut slot = None;
            for (j, p) in row.iter().enumerate() {
                if pair == Some(p.id) || fragments
                    .get(&p.id)
                    .is_some_and(|&(n, close, bad)| n >= 3 && close * 2 > n && !bad)
                {
                    if slot.is_some() {
                        return false;
                    }
                    slot = Some(j);
                    dot.x = p.x;
                    dot.y = p.y;
                }
            }
            if slot.is_none() && row.len() >= 11
                || row.iter().enumerate().any(|(j, p)| {
                    Some(j) != slot && (dot.distance(*p) < 1.6 || (x - p.x).hypot(y - p.y) < 1.6)
                })
            {
                return false;
            }
            pending.push((i, slot, dot));
        }
        if let Some(p) = prev {
            if p.distance(dot) > 1.1 + 12. * (f[i].t - f[i - 1].t) as f32 {
                return false;
            }
        }
        prev = Some(dot);
    }
    if let Some((id, j, dot)) = follow {
        if fragments.get(&id).is_some_and(|&(n, close, bad)| n >= 3 && close * 2 > n && !bad) {
            layers[b + 1][side][j] = dot;
        }
    }
    for (i, slot, dot) in pending {
        let row = &mut layers[i][side];
        if let Some(j) = slot {
            row[j] = dot;
        } else {
            row.push(dot);
        }
    }
    true
}

fn apply_span(
    f: &[TrackFrame],
    layers: &mut [Layer],
    side: usize,
    span: &Span,
    fragments: &[i32],
) -> bool {
    let a = span.start;
    if !(3..=49).contains(&span.points.len())
        || span.id < 0
        || a >= f.len()
        || span.points.len() > f.len() - a
    {
        return false;
    }
    let b = a + span.points.len() - 1;
    let end_id = span.end_id.unwrap_or(span.id);
    if end_id < 0 {
        return false;
    }
    if end_id != span.id {
        if !span.replaced.is_empty()
            || layers[a][side].iter().any(|q| q.id == end_id)
            || layers[b][side].iter().any(|q| q.id == span.id)
            || layers[b - 1][side].iter().any(|q| q.next_id == end_id)
        {
            return false;
        }
    }
    let endpoint = |i: usize| {
        let expected = if i == b { end_id } else { span.id };
        let mut hits = layers[i][side].iter().filter(|d| d.id == expected);
        let dot = *hits.next()?;
        let [x, y] = span.points[i - a];
        (!dot.estimate && hits.next().is_none() && (x - dot.x).hypot(y - dot.y) < 0.02)
            .then_some(dot)
    };
    let (Some(first), Some(last)) = (endpoint(a), endpoint(b)) else {
        return false;
    };
    if first.keeper != last.keeper || span.replaced.iter().any(|&i| i <= a || i >= b) {
        return false;
    }
    let mut name = None;
    let mut pending = Vec::new();
    for i in a..=b {
        if i > a && !continuous(f, i) {
            return false;
        }
        let team = if side == 0 { &f[i].home } else { &f[i].away };
        for p in team
            .iter()
            .filter(|p| (p.tid == span.id || p.tid == end_id) && !p.username.is_empty())
        {
            if name.is_some_and(|n| n != p.username.as_str()) {
                return false;
            }
            name = Some(p.username.as_str());
        }
        let [x, y] = span.points[i - a];
        if !(0.0..=105.0).contains(&x) || !(0.0..=68.0).contains(&y) {
            return false;
        }
        if i > a {
            let [u, v] = span.points[i - a - 1];
            if (x - u).hypot(y - v) > 1.1 + 12. * (f[i].t - f[i - 1].t) as f32 {
                return false;
            }
        }
        if i == a || i == b {
            continue;
        }
        let dot = Dot {
            x,
            y,
            estimate: true,
            next_id: if i + 1 == b { end_id } else { span.id },
            ..first
        };
        let row = &layers[i][side];
        if end_id != span.id && row.iter().any(|p| p.id == end_id || p.next_id == span.id) {
            return false;
        }
        let matches: Vec<_> = row
            .iter()
            .enumerate()
            .filter(|(_, q)| fragments.contains(&q.id))
            .collect();
        if !matches.is_empty() {
            if matches.len() != 1
                || matches[0].1.estimate
                || row
                    .iter()
                    .any(|q| q.id != matches[0].1.id && q.distance(dot) < 2.5)
            {
                return false;
            }
            pending.push((i, Some(matches[0].0), dot));
            continue;
        }
        if row.iter().any(|q| q.id != dot.id && q.distance(dot) < 1.6) {
            return false;
        }
        let indices: Vec<_> = row
            .iter()
            .enumerate()
            .filter(|(_, q)| q.id == dot.id)
            .map(|(j, _)| j)
            .collect();
        if span.replaced.contains(&i) {
            if indices.len() != 1 || row[indices[0]].estimate {
                return false;
            }
        } else if !indices.is_empty() || row.len() >= 11 {
            return false;
        }
        pending.push((i, indices.first().copied(), dot));
    }
    for (i, index, dot) in pending {
        let row = &mut layers[i][side];
        if let Some(j) = index {
            row[j] = dot;
        } else {
            row.push(dot);
        }
    }
    true
}

// Join a one-step handoff only in the display layer. Track IDs and observed
// coordinates remain untouched. Two distinct anonymous fragments must agree
// on velocity, with no competing body near either end.
fn join_handoffs(f: &[TrackFrame], layers: &mut [Layer], side: usize) {
    use std::collections::HashSet;
    let named: HashSet<_> = f
        .iter()
        .flat_map(|frame| if side == 0 { &frame.home } else { &frame.away })
        .filter(|p| !p.username.is_empty())
        .map(|p| p.tid)
        .collect();
    let observed = |p: Dot| p.id >= 0 && !p.estimate && p.id == p.next_id && !named.contains(&p.id);
    for i in 2..f.len().saturating_sub(1) {
        if !(i - 1..=i + 1).all(|k| continuous(f, k)) {
            continue;
        }
        let dt = f[i].t - f[i - 1].t;
        let before = f[i - 1].t - f[i - 2].t;
        let after = f[i + 1].t - f[i].t;
        let (left, right) = layers.split_at_mut(i);
        let (earlier, last) = left.split_at_mut(i - 1);
        let a = &mut last[0][side];
        let b = &right[0][side];
        for j in 0..a.len() {
            let p = a[j];
            if !observed(p)
                || b.iter().any(|q| q.id == p.id)
                || a.iter()
                    .enumerate()
                    .any(|(k, r)| k != j && (r.id == p.id || r.distance(p) < 3.))
            {
                continue;
            }
            let Some(prev) = neighbor(&earlier[i - 2][side], p, before, false) else {
                continue;
            };
            if prev.estimate || prev.keeper != p.keeper {
                continue;
            }
            let mut candidates = b
                .iter()
                .filter(|q| p.distance(**q) <= (0.65 + 12. * dt as f32).min(2.6));
            let Some(&q) = candidates.next() else {
                continue;
            };
            if candidates.next().is_some()
                || !observed(q)
                || q.keeper != p.keeper
                || a.iter().any(|r| {
                    r.id == q.id || r.next_id == q.id || (r.id != p.id && r.distance(q) < 2.6)
                })
                || b.iter()
                    .filter(|r| r.id == q.id || r.distance(q) < 3.)
                    .count()
                    != 1
            {
                continue;
            }
            let Some(next) = neighbor(&right[1][side], q, after, true) else {
                continue;
            };
            if next.estimate || next.keeper != q.keeper {
                continue;
            }
            let forward = p.mix(prev, -(dt / before) as f32).distance(q);
            let backward = q.mix(next, -(dt / after) as f32).distance(p);
            if forward.max(backward) <= 1.65 && forward + backward <= 2.4 {
                a[j].next_id = q.id;
            }
        }
    }
}

// An anonymous camera fragment can cover one missing radar sample and
// alternate with the same radar ID several times. Link observed endpoints
// only. A single simultaneous appearance anywhere vetoes the pair.
fn join_alternating(f: &[TrackFrame], layers: &mut [Layer], side: usize) {
    use std::collections::HashSet;
    let mut named = HashSet::new();
    let mut times: HashMap<i32, Vec<usize>> = HashMap::new();
    for (i, frame) in f.iter().enumerate() {
        for p in if side == 0 { &frame.home } else { &frame.away } {
            if !p.username.is_empty() {
                named.insert(p.tid);
            }
        }
        for p in &layers[i][side] {
            times.entry(p.id).or_default().push(i);
        }
    }
    let mut overlap = HashMap::new();
    let isolated = |row: &[Dot], p: Dot| {
        p.id >= 0
            && !p.estimate
            && !named.contains(&p.id)
            && row
                .iter()
                .filter(|q| q.id == p.id || p.distance(**q) < 3.)
                .count()
                == 1
    };
    let mut links = Vec::new();
    for i in 1..f.len().saturating_sub(1) {
        if !continuous(f, i) || !continuous(f, i + 1) {
            continue;
        }
        let (a, b, c) = (&layers[i - 1][side], &layers[i][side], &layers[i + 1][side]);
        let before = (f[i].t - f[i - 1].t) as f32;
        let after = (f[i + 1].t - f[i].t) as f32;
        if before.max(after) > 0.21 {
            continue;
        }
        for (u, p) in a.iter().enumerate() {
            if p.next_id != p.id
                || b.iter().any(|q| q.id == p.id || q.next_id == p.id)
                || !isolated(a, *p)
            {
                continue;
            }
            let Some(r) = c.iter().find(|r| r.id == p.id) else {
                continue;
            };
            if !isolated(c, *r) || p.keeper != r.keeper {
                continue;
            }
            let mid = p.mix(*r, before / (before + after));
            let mut candidates = b
                .iter()
                .enumerate()
                .filter(|(_, q)| mid.distance(**q) <= 1.25);
            let Some((v, q)) = candidates.next() else {
                continue;
            };
            if candidates.next().is_some()
                || !isolated(b, *q)
                || q.keeper != p.keeper
                || q.next_id != q.id
                || a.iter().any(|d| d.id == q.id || d.next_id == q.id)
                || c.iter().any(|d| d.id == q.id)
                || p.distance(*q) > 0.55 + 11. * before
                || q.distance(*r) > 0.55 + 11. * after
            {
                continue;
            }
            let key = (p.id.min(q.id), p.id.max(q.id));
            if *overlap.entry(key).or_insert_with(|| {
                let (x, y) = (&times[&p.id], &times[&q.id]);
                let (short, long) = if x.len() < y.len() { (x, y) } else { (y, x) };
                short.iter().any(|t| long.binary_search(t).is_ok())
            }) {
                continue;
            }
            links.push((i - 1, u, q.id));
            links.push((i, v, r.id));
        }
    }
    // Multiple triples may agree on an edge. Refuse all competing mappings.
    let mut from = HashMap::new();
    let mut to = HashMap::new();
    for &(i, j, id) in &links {
        let target = from.entry((i, j)).or_insert(Some(id));
        if *target != Some(id) {
            *target = None;
        }
        let source = to.entry((i, id)).or_insert(Some(j));
        if *source != Some(j) {
            *source = None;
        }
    }
    for (i, j, id) in links {
        if from[&(i, j)] == Some(id) && to[&(i, id)] == Some(j) {
            layers[i][side][j].next_id = id;
        }
    }
}

pub fn prepare(f: &[TrackFrame]) -> Vec<Layer> {
    prepare_with_cache(f, None)
}

pub fn prepare_with_cache(f: &[TrackFrame], cache: Option<&Cache>) -> Vec<Layer> {
    prepare_layers(f, cache, true)
}

fn prepare_layers(f: &[TrackFrame], cache: Option<&Cache>, handoffs: bool) -> Vec<Layer> {
    let mut layers: Vec<Layer> = f
        .iter()
        .map(|frame| {
            [&frame.home, &frame.away].map(|team| {
                team.iter()
                    .map(|p| Dot {
                        id: p.tid,
                        next_id: p.tid,
                        x: p.x,
                        y: p.y,
                        keeper: p.is_gk,
                        opacity: 1.,
                        estimate: false,
                    })
                    .collect()
            })
        })
        .collect();
    if let Some(cache) = cache {
        let mut life = HashMap::new();
        let mut names = HashMap::new();
        for (i, frame) in f.iter().enumerate() {
            let team = if cache.side == 0 {
                &frame.home
            } else {
                &frame.away
            };
            for p in team {
                life.entry(p.tid).or_insert((i, i)).1 = i;
                if !p.username.is_empty() {
                    let name = names.entry(p.tid).or_insert(Some(p.username.as_str()));
                    if *name != Some(p.username.as_str()) {
                        *name = None;
                    }
                }
            }
        }
        for span in &cache.spans {
            if let Some(end) = span.end_id {
                let Some(&(_, last)) = life.get(&span.id) else {
                    continue;
                };
                let Some(&(first, _)) = life.get(&end) else {
                    continue;
                };
                if last != span.start || first <= last || first - last + 1 != span.points.len() {
                    continue;
                }
                let left = names.get(&span.id);
                let right = names.get(&end);
                if left == Some(&None)
                    || right == Some(&None)
                    || (left.is_some() && right.is_some() && left != right)
                {
                    continue;
                }
            }
            // Short anonymous fragments may already occupy a camera-supported path.
            // Reuse a slot only when the entire fragment agrees, never a partial crossing.
            let mut fragments = Vec::new();
            if span.end_id.is_some()
                && (5..=49).contains(&span.points.len())
                && span.start < f.len()
                && span.points.len() <= f.len() - span.start
            {
                let b = span.start + span.points.len() - 1;
                let mut errors: HashMap<i32, Vec<f32>> = HashMap::new();
                for i in span.start + 1..b {
                    let team = if cache.side == 0 {
                        &f[i].home
                    } else {
                        &f[i].away
                    };
                    let [x, y] = span.points[i - span.start];
                    for p in team {
                        let (first, last) = life[&p.tid];
                        if p.tid < 0
                            || first <= span.start
                            || last >= b
                            || names.contains_key(&p.tid)
                        {
                            continue;
                        }
                        errors.entry(p.tid).or_default().push(if p.is_gk {
                            f32::INFINITY
                        } else {
                            (x - p.x).hypot(y - p.y)
                        });
                    }
                }
                for (id, err) in errors {
                    if err.len() >= 3
                        && err.iter().all(|&d| d < 2.)
                        && err.iter().filter(|&&d| d < 1.).count() * 2 > err.len()
                    {
                        fragments.push(id);
                    }
                }
            }
            apply_span(f, &mut layers, cache.side, span, &fragments);
        }
        for joint in &cache.joint {
            apply_joint(f, &mut layers, cache.side, joint, &life, &names);
        }
    }
    for side in 0..2 {
        let mut last: HashMap<i32, usize> = HashMap::new();
        for i in 0..f.len() {
            if !continuous(f, i) {
                last.clear();
            }
            if !f[i].visible {
                continue;
            }
            let team = if side == 0 { &f[i].home } else { &f[i].away };
            for (j, p) in team.iter().enumerate() {
                if layers[i][side][j].estimate {
                    last.remove(&p.tid);
                    continue;
                }
                if p.tid < 0 || team.iter().filter(|q| q.tid == p.tid).count() != 1 {
                    last.remove(&p.tid);
                    continue;
                }
                let Some(a) = last.insert(p.tid, i) else {
                    continue;
                };
                let dt = f[i].t - f[a].t;
                if a + 1 == i || dt > 1.01 {
                    continue;
                }
                let end = layers[i][side][j];
                let Some(start) = neighbor(&layers[a][side], end, dt, false) else {
                    continue;
                };
                let first = if side == 0 { &f[a].home } else { &f[a].away };
                if first.iter().any(|q| {
                    q.tid == p.tid
                        && !q.username.is_empty()
                        && !p.username.is_empty()
                        && q.username != p.username
                }) {
                    continue;
                }
                let at = |k: usize| Dot {
                    estimate: true,
                    opacity: 1.0,
                    ..start.mix(end, ((f[k].t - f[a].t) / dt) as f32)
                };
                if (a + 1..i).any(|k| {
                    layers[k][side].len() >= 11
                        || layers[k][side]
                            .iter()
                            .any(|q| q.id == p.tid || q.distance(at(k)) < 1.6)
                }) {
                    continue;
                }
                for k in a + 1..i {
                    layers[k][side].push(at(k));
                }
            }
        }
        // Apply bounded anonymous repairs after ordinary same-ID interpolation.
        // Never replace a measurement or remove a name to fit a continuation.
        if let Some(cache) = cache.filter(|c| !c.anonymous.is_empty()) {
            let mut life = HashMap::new();
            for (i, frame) in f.iter().enumerate() {
                let team = if side == 0 { &frame.home } else { &frame.away };
                for p in team {
                    let entry = life.entry(p.tid).or_insert((i, i, false));
                    entry.1 = i;
                    entry.2 |= !p.username.is_empty() || p.is_gk;
                }
            }
            for (s, span) in &cache.anonymous {
                if *s != side || !span.replaced.is_empty() || !(3..=11).contains(&span.points.len()) {
                    continue;
                }
                let Some(end) = span.end_id else { continue };
                let (Some(&(_, a, false)), Some(&(b, _, false))) =
                    (life.get(&span.id), life.get(&end)) else { continue };
                if a != span.start || b <= a || b - a + 1 != span.points.len() {
                    continue;
                }
                // During a handoff, the last estimate must point to a unique destination.
                apply_span(f, &mut layers, side, span, &[]);
            }
        }
        if handoffs {
            join_handoffs(f, &mut layers, side);
            join_alternating(f, &mut layers, side);
        }
        // Fade only in sample(), when a marker actually enters or exits.
        // Tapering here also dims valid observations on neighbouring steps.
    }
    layers
}

pub fn sample(f: &[TrackFrame], layers: &[Layer], i: usize, t: f64) -> Layer {
    if i + 1 >= f.len() || !continuous(f, i + 1) {
        return layers[i].clone();
    }
    let dt = f[i + 1].t - f[i].t;
    let u = ((t - f[i].t) / dt).clamp(0., 1.) as f32;
    std::array::from_fn(|s| {
        let a = &layers[i][s];
        let b = &layers[i + 1][s];
        let mut out = Vec::with_capacity(12);
        for &d in a {
            if let Some(q) = neighbor(b, d, dt, true) {
                out.push(d.mix(q, u));
            } else if d.id < 0 {
                out.push(d);
            } else if let Some(q) = b.iter().find(|q| q.id == d.id) {
                // Incompatible positions with one ID must never become two players.
                // An incompatible step has no defensible intermediate position.
                // Keep the nearest sample visible without drawing a path through it.
                out.push(if u < 0.5 { d } else { *q });
            } else {
                out.push(Dot {
                    opacity: d.opacity * (1. - u),
                    ..d
                });
            }
        }
        for &q in b {
            if q.id >= 0 && u > 0. && !a.iter().any(|d| d.next_id == q.id) {
                out.push(Dot {
                    opacity: q.opacity * u,
                    ..q
                });
            }
        }
        out
    })
}

#[derive(Clone, Copy, Debug, Default)]
pub struct BallSample {
    pub point: Option<(f32, f32)>,
    pub estimated: bool,
    stop: bool,
}

fn ball_step(p: (f32, f32), q: (f32, f32), dt: f64) -> bool {
    (p.0 - q.0).hypot(p.1 - q.1) <= 1.1 + 38. * dt as f32
}

pub fn prepare_ball(f: &[TrackFrame], cache: Option<&Cache>) -> Vec<BallSample> {
    let mut out: Vec<_> = f
        .iter()
        .map(|r| BallSample {
            point: r.ball,
            ..Default::default()
        })
        .collect();
    let Some(cache) = cache else { return out };
    for &i in &cache.ball_stops {
        if let Some(b) = out.get_mut(i) {
            b.stop = true;
        }
    }
    if cache.balls.len() > f.len() || cache.balls.windows(2).any(|p| p[0].0 >= p[1].0) {
        return out;
    }
    for &(i, [x, y]) in &cache.balls {
        if i >= f.len()
            || !continuous(f, i)
            || f[i].ball.is_some()
            || !(0.0..=105.).contains(&x)
            || !(0.0..=68.).contains(&y)
        {
            continue;
        }
        out[i].point = Some((x, y));
        out[i].estimated = true;
    }
    // Apply each estimated passage as a unit. Reject a jump to either raw flank.
    let mut i = 0;
    while i < f.len() {
        if !out[i].estimated {
            i += 1;
            continue;
        }
        let a = i;
        while i < f.len() && out[i].estimated {
            i += 1;
        }
        let b = i;
        let left = out[a - 1].point.is_some();
        let right = b < f.len() && continuous(f, b) && out[b].point.is_some();
        let jump = (a..b + usize::from(right)).any(|k| match (out[k - 1].point, out[k].point) {
            (Some(p), Some(q)) => !ball_step(p, q, f[k].t - f[k - 1].t),
            _ => false,
        });
        if jump || (!left && !right && b - a < 4) {
            for v in &mut out[a..b] {
                v.point = None;
                v.estimated = false;
            }
        }
    }
    out
}

pub fn ball_at(
    f: &[TrackFrame],
    samples: &[BallSample],
    i: usize,
    t: f64,
    smooth: bool,
) -> (BallSample, Vec<(f32, f32)>) {
    let at = |k: usize| {
        if smooth {
            samples[k]
        } else {
            BallSample {
                point: f[k].ball,
                ..Default::default()
            }
        }
    };
    let mut current = at(i);
    let mut trail = Vec::new();
    if let Some(p) = current.point {
        if smooth
            && i + 1 < f.len()
            && continuous(f, i + 1)
            && !current.stop
            && !samples[i + 1].stop
        {
            if let Some(q) = samples[i + 1].point {
                let dt = f[i + 1].t - f[i].t;
                if ball_step(p, q, dt) {
                    let u = ((t - f[i].t) / dt).clamp(0., 1.) as f32;
                    current.point = Some((p.0 + (q.0 - p.0) * u, p.1 + (q.1 - p.1) * u));
                    current.estimated |= u > 0. && samples[i + 1].estimated;
                }
            }
        }
        let mut last = p;
        trail.push(current.point.unwrap());
        for k in (i.saturating_sub(24)..i).rev() {
            if !continuous(f, k + 1) {
                break;
            }
            let Some(q) = at(k).point else { break };
            if !ball_step(q, last, f[k + 1].t - f[k].t) {
                break;
            }
            trail.push(q);
            last = q;
        }
        trail.reverse();
    }
    (current, trail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::runs::{load_run, TrackDot};

    #[test]
    #[ignore = "requires local fixture archive"]
    fn camera_curve_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("curve-worker"), id).unwrap();
        let prior = load_run(&root.join("blackout-worker"), id).unwrap();
        for (start,end,key,next) in [(1835,1859,517,532),(5130,5141,1313,1377)] {
            let f = &run.frames;
            let mut added = 0;
            for i in start+1..end {
                let row = &run.playback[i][1];
                let hits: Vec<_> = row.iter().filter(|d| d.id == key).collect();
                assert_eq!(hits.len(), 1, "Missing camera path at {i}");
                assert_eq!(hits[0].next_id, if i+1 == end { next } else { key });
                let mid = sample(f, &run.playback, i, (f[i].t + f[i+1].t)*0.5);
                assert_eq!(mid[1].iter().filter(|d| d.id == key && d.opacity == 1.).count(), 1);
                added += row.len().saturating_sub(prior.playback[i][1].len());
            }
            let newly_linked = (start+1..end).filter(|&i|
                !prior.playback[i][1].iter().any(|d| d.id == key)).count();
            println!("Curve {start} through {end}, additional native positions {added}, newly linked {newly_linked}");
            assert!(newly_linked > 0);
            if start == 1835 {
                assert_eq!(added, 15);
            } else {
                // The anonymous camera path was already visible in this interval.
                // Keep its measured positions, including the final one after the return.
                assert_eq!(added, 0);
                for i in start+1..=end+1 {
                    for source in f[i].away.iter().filter(|p| p.tid == 2039) {
                        let linked = if i > end { next } else { key };
                        assert!(run.playback[i][1].iter().any(|p|
                            p.id == linked && p.estimate && p.x == source.x && p.y == source.y));
                    }
                }
            }
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn camera_curve_follow_guards() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation/curve-worker");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root, id).unwrap();
        let file = std::fs::read(root.join(id).join("playback.json")).unwrap();
        let mut cache: Cache = serde_json::from_slice(&file).unwrap();
        cache.joint.retain(|p| p.start == 5130);
        cache.spans.clear();
        let good = cache.joint[0].follow.unwrap();
        for case in 0..8 {
            let mut rows = run.frames.clone();
            cache.joint[0].follow = Some(good);
            match case {
                0 => cache.joint[0].follow = None,
                1 => cache.joint[0].follow = Some([50., 54.]),
                2 => rows[5142].cut = true,
                3 => rows[5142].away.iter_mut().find(|p| p.tid == 2039).unwrap().username = "Other".into(),
                4 => rows[5142].away.iter_mut().find(|p| p.tid == 2039).unwrap().x += 4.,
                5 => rows[5143].away.retain(|p| p.tid != 1377),
                6 => cache.joint[0].follow = Some([f32::NAN, 54.]),
                _ => {
                    let mut extra = rows[5142].away.iter().find(|p| p.tid == 2039).unwrap().clone();
                    extra.tid = 99999;
                    rows[5142].away.push(extra);
                }
            }
            let layers = prepare_with_cache(&rows, Some(&cache));
            assert!(layers[5131][1].iter().any(|d| d.id == 2039), "case {case}");
            assert!(layers[5142][1].iter().any(|d| d.id == 2039), "case {case}");
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn blackout_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("blackout-worker"), id).unwrap();
        let prior = load_run(&root.join("flight-final-worker"), id).unwrap();
        let f = &run.frames;
        for i in 1396..1402 {
            assert!(prior.playback[i][1].is_empty() && f[i].away.is_empty());
            let team = &run.playback[i][1];
            assert_eq!(team.len(), 1);
            assert!(team[0].estimate && team[0].opacity == 1.);
            let mid = sample(f, &run.playback, i, (f[i].t + f[i+1].t) * 0.5);
            assert_eq!(mid[1].iter().filter(|p| p.id == team[0].id && p.opacity == 1.).count(), 1);
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn flight_radar_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("flight-final-worker"), id).unwrap();
        let prior = load_run(&root.join("opening-worker"), id).unwrap();
        let counts = |f: &[TrackFrame], b: &[BallSample]| {
            let losses = (1..f.len()).filter(|&i| continuous(f, i)
                && b[i-1].point.is_some() && b[i].point.is_none()).count();
            (b.iter().filter(|s| s.point.is_some()).count(), losses)
        };
        let f = &run.frames;
        let b = &run.ball_playback;
        let before = counts(&prior.frames, &prior.ball_playback);
        let after = counts(f, b);
        println!("Native ball samples and losses {before:?} to {after:?}");
        assert!(after.0 > before.0 && after.1 < before.1);
        for i in 0..f.len() {
            assert_eq!(ball_at(f,b,i,f[i].t,false).0.point, f[i].ball);
        }
        for i in 583..594 {
            let (s, _) = ball_at(f,b,i,(f[i].t+f[i+1].t)*0.5,true);
            if i < 585 {
                assert!(f[i].ball.is_none() && s.estimated);
            }
            assert!(s.point.unwrap().1 > 25.);
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn kickoff_ring_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("opening-worker"), id).unwrap();
        let prior = load_run(&root.join("short-worker"), id).unwrap();
        let mut added = 0;
        let mut balls = 0;
        for i in 100..109 {
            let f = &run.frames;
            let team = &run.playback[i][1];
            assert!(prior.playback[i][1].is_empty());
            assert!(team.len() >= 9 && team.len() <= 10);
            assert!(team.iter().all(|d| d.estimate && d.opacity == 1.));
            assert!(f[i].away.is_empty() && f[i].ball.is_none());
            let mid = sample(f, &run.playback, i, (f[i].t + f[i+1].t) * 0.5);
            for p in team {
                let mut hits = mid[1].iter().filter(|d| d.id == p.id);
                assert_eq!(hits.next().unwrap().opacity, 1.);
                assert!(hits.next().is_none());
            }
            added += team.len();
            if run.ball_playback[i].point.is_some() {
                assert!(run.ball_playback[i].estimated);
                balls += 1;
            }
        }
        println!("Kickoff positions {added}, ball samples {balls}");
        assert_eq!(balls, 9);
        assert!(run.playback[99][1].is_empty());
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn short_motion_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("short-worker"), id).unwrap();
        let prior = load_run(&root.join("sparse-worker"), id).unwrap();
        let mut added = 0;
        for (i, layer) in run.playback.iter().enumerate() {
            assert_eq!(layer[0].len(), prior.playback[i][0].len());
            assert!(layer[1].len() <= 11);
            let mut ids = std::collections::HashSet::new();
            for p in &layer[1] {
                assert!(ids.insert(p.id));
            }
            added += layer[1].len() as i32 - prior.playback[i][1].len() as i32;
        }
        let mut verified = 0;
        for (a, b, key) in [(1973, 1977, 577), (4451, 4455, 1189)] {
            let f = &run.frames;
            for i in a..b {
                let p = *run.playback[i][1].iter().find(|p| p.id == key).unwrap();
                let dt = f[i+1].t - f[i].t;
                let q = neighbor(&run.playback[i+1][1], p, dt, true).unwrap();
                if i > a {
                    assert!(p.estimate);
                }
                for u in [0.1, 0.5, 0.9] {
                    let step = sample(f, &run.playback, i, f[i].t + dt * u);
                    let mut dots = step[1].iter().filter(|v| v.id == key);
                    let dot = dots.next().unwrap();
                    assert!(dots.next().is_none() && dot.opacity == 1.);
                    assert!(dot.distance(p.mix(q, u as f32)) < 0.001);
                    verified += 1;
                }
            }
        }
        println!("Short paths {added} net new locations, {verified} RCB checks");
        assert!(added >= 0);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn sparse_motion_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("sparse-worker"), id).unwrap();
        let prior = load_run(&root.join("hud-worker"), id).unwrap();
        let mut added = 0;
        for i in 2146..2195 {
            let f = &run.frames;
            let dt = f[i + 1].t - f[i].t;
            let row = &run.playback[i][1];
            let p = *row.iter().find(|p| p.id == 635).unwrap_or_else(|| panic!("Missing RCB at {i}"));
            let q = neighbor(&run.playback[i + 1][1], p, dt, true).unwrap();
            assert_eq!(q.id, if i == 2194 { 647 } else { 635 });
            assert!(row.len() <= 11);
            let mid = sample(f, &run.playback, i, f[i].t + dt * 0.5);
            let mut dots = mid[1].iter().filter(|v| v.id == p.id || v.id == q.id);
            let dot = dots.next().unwrap();
            assert!(dots.next().is_none() && dot.opacity == 1.);
            assert!(dot.distance(p.mix(q, 0.5)) < 0.001);
            // The old viewer also interpolates one missing sample at 2185.
            // Compare against the actual camera observations in the world.
            for old in prior.playback[i][1].iter().filter(|d| d.id == 1715) {
                if old.estimate {
                    assert_eq!(i, 2185);
                } else {
                    assert!(old.distance(p) < 0.001, "Changed observation at {i}");
                }
            }
            added += row.len() as i32 - prior.playback[i][1].len() as i32;
        }
        println!("Sparse RCB, 49 midpoints and {added} additional locations");
        assert!(added > 35);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn scoreboard_motion_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("hud-worker"), id).unwrap();
        let prior = load_run(&root.join("handoff-worker"), id).unwrap();
        let result: serde_json::Value = serde_json::from_slice(
            &std::fs::read(root.join("hud-worker.json")).unwrap(),
        ).unwrap();
        let gaps = result["coverage"]["scoreboard_fades"].as_array().unwrap();
        assert_eq!(run.frames.len(), prior.frames.len());
        let mut steps = 0;
        let mut links = [0, 0];
        let mut locations = [0, 0];
        for gap in gaps {
            let a = gap[0].as_u64().unwrap() as usize;
            let b = gap[1].as_u64().unwrap() as usize;
            for i in a - 1..b {
                let f = &run.frames;
                assert!(continuous(f, i + 1));
                let dt = f[i + 1].t - f[i].t;
                let mid = sample(f, &run.playback, i, f[i].t + dt * 0.5);
                for side in 0..2 {
                    let row = &run.playback[i][side];
                    if i >= a {
                        assert!(prior.playback[i][side].is_empty());
                        assert!(row.len() <= 11);
                        locations[side] += row.len();
                    }
                    for &p in row {
                        if let Some(q) = neighbor(&run.playback[i + 1][side], p, dt, true) {
                            let expected = p.mix(q, 0.5);
                            let mut found = mid[side].iter().filter(|v| v.id == expected.id);
                            let dot = found.next().unwrap();
                            assert!(found.next().is_none() && dot.opacity == 1.);
                            assert!(dot.distance(expected) < 0.001);
                            links[side] += 1;
                        }
                    }
                }
            }
            steps += b - a;
        }
        println!("Scoreboard recovery {steps} steps, locations {locations:?}, midpoint links {links:?}");
        assert!(steps > 100 && locations.iter().all(|n| *n > 5 * steps));
        assert!(links.iter().all(|n| *n > 5 * steps));
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn disc_motion_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("handoff-worker"), id).unwrap();
        let prior = load_run(&root.join("excursion-worker"), id).unwrap();
        let f = &run.frames;
        let mut added = 0;
        for (i, layer) in run.playback.iter().enumerate() {
            assert_eq!(layer[0].len(), prior.playback[i][0].len());
            assert!(layer[1].len() <= 11);
            let mut ids = std::collections::HashSet::new();
            for p in &layer[1] {
                assert!(ids.insert(p.id));
            }
            added += layer[1].len() as i32 - prior.playback[i][1].len() as i32;
        }
        let audit: serde_json::Value = serde_json::from_slice(
            &std::fs::read(root.join("handoff-worker-audit.json")).unwrap(),
        ).unwrap();
        let mut accepted = Vec::new();
        for row in audit["windows"].as_array().unwrap() {
            let a = row[1].as_u64().unwrap() as usize;
            let b = row[2].as_u64().unwrap() as usize;
            for tid in row[5].as_array().unwrap() {
                let key = tid.as_i64().unwrap() as i32;
                if !(a+1..b).all(|i| run.playback[i][1].iter().any(|d| d.id == key && d.estimate)) {
                    continue;
                }
                for i in a..b {
                    let dt = f[i+1].t - f[i].t;
                    let p = *run.playback[i][1].iter().find(|p| p.id == key).unwrap();
                    let q = neighbor(&run.playback[i+1][1], p, dt, true).unwrap();
                    let layer = sample(f, &run.playback, i, f[i].t + dt * 0.5);
                    let mut dots = layer[1].iter().filter(|v| v.id == key || v.id == q.id);
                    let dot = dots.next().unwrap();
                    assert!(dots.next().is_none() && dot.opacity == 1.);
                    assert!(dot.distance(p.mix(q, 0.5)) < 0.001);
                }
                accepted.push(a);
            }
        }
        println!("Disc paths {accepted:?}, net additional locations {added}");
        assert!(added > 0 && accepted.contains(&3300) && accepted.contains(&3440));
        assert!(accepted.contains(&737) && accepted.contains(&2238));
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn reset_and_excursion_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("validation/excursion-worker");
        let run = load_run(&root, "auto_1658021_atlantico_cf_vs_siege_at_4970").unwrap();
        let f = &run.frames;
        for i in [397, 400, 1405, 1408, 1918, 1921, 2091, 2094, 2403, 2410, 3363, 3369] {
            assert!(f[i].cut && !continuous(f, i));
        }
        for (i, x, y) in [
            (2983, 26.250, 49.075),
            (3313, 18.131, 50.679),
            (3335, 103.376, 34.000),
        ] {
            let layer = sample(f, &run.playback, i, f[i].t);
            let mut dots = layer[1].iter().filter(|d| (d.x - x).hypot(d.y - y) < 0.02);
            let d = dots.next().unwrap_or_else(|| panic!("missing replacement at {i}"));
            assert!(dots.next().is_none() && d.estimate && d.opacity == 1.);
            for j in [i - 1, i] {
                let between = sample(f, &run.playback, j, (f[j].t + f[j + 1].t) * 0.5);
                assert_eq!(between[1].iter().filter(|p| p.id == d.id && p.opacity == 1.).count(), 1);
            }
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn anonymous_gap_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let dir = root.join("continuity-noir-20261213T113644Z");
        let id = "auto_1664581_noir_nexo_vs_acg_prolific";
        let run = load_run(&dir, id).unwrap();
        let cache: Cache = serde_json::from_slice(&std::fs::read(root.join("extended-native.json")).unwrap()).unwrap();
        assert_eq!(cache.source_crc, crc32fast::hash(&std::fs::read(dir.join(id).join("match_analysis.json")).unwrap()));
        let f = &run.frames;
        let old = prepare(f);
        let new = prepare_with_cache(f, Some(&cache));
        let mut added = [0; 2];
        let mut dips = [[0; 2]; 2];
        let mut complete = [0; 2];
        for i in 0..f.len() {
            for (j, layer) in [&old, &new].into_iter().enumerate() {
                if layer[i].iter().all(|row| row.len() == 11) { complete[j] += 1; }
                for side in 0..2 {
                    let row = &layer[i][side];
                    assert!(row.len() <= 11);
                    if continuous(f,i) && i+1 < f.len() && continuous(f,i+1) {
                        let adjacent = layer[i-1][side].len().min(layer[i+1][side].len());
                        dips[j][side] += adjacent.saturating_sub(row.len());
                    }
                }
            }
            for side in 0..2 {
                let row = &new[i][side];
                for p in &old[i][side] {
                    assert!(row.iter().any(|d| d.id == p.id && d.x == p.x && d.y == p.y && d.estimate == p.estimate));
                }
                for d in &row[old[i][side].len()..] {
                    assert!(d.estimate && continuous(f,i) && continuous(f,i+1));
                    let mid = sample(f,&new,i,(f[i].t+f[i+1].t)*0.5);
                    assert_eq!(mid[side].iter().filter(|q| q.id == d.id && q.opacity==1.).count(),1);
                    added[side] += 1;
                }
            }
        }
        println!("anonymous estimates {added:?}, isolated deficits {dips:?}, complete {complete:?}");
        assert!(added.iter().all(|n| *n>0));
        assert!(dips[1].iter().sum::<usize>() < dips[0].iter().sum::<usize>());
        assert!(complete[1]>complete[0]);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn paired_hud_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation");
        let id = "auto_1664581_noir_nexo_vs_acg_prolific";
        let dir = std::fs::read_dir(root).unwrap().flatten()
            .filter(|e| e.file_name().to_string_lossy().starts_with("continuity-noir-"))
            .map(|e| e.path())
            .filter(|p| p.join("camera-positions.json").exists())
            .max().expect("run check_triangle_camera first");
        let run = load_run(&dir, id).unwrap();
        let f = &run.frames;
        assert_eq!(f.len(), 6085);
        let mut filled = [0; 2];
        let mut missing = [0; 2];
        let mut interruptions = [0; 2];
        let mut midpoint_peaks = [0; 2];
        let mut isolated_losses = [0; 2];
        let mut complete = 0;
        let mut endings = [0; 2];
        for i in 0..f.len() {
            let at = sample(f, &run.playback, i, f[i].t);
            let half = sample(f, &run.playback, i, f[i].t + 0.083);
            if at.iter().all(|side| side.len() == 11) { complete += 1; }
            for (s, raw) in [&f[i].home, &f[i].away].into_iter().enumerate() {
                let row = &at[s];
                assert!(row.len() <= 11);
                let mut ids = std::collections::HashSet::new();
                for d in row {
                    assert!(ids.insert(d.id));
                    if d.estimate {
                        assert!(continuous(f, i));
                        filled[s] += 1;
                    }
                }
                for p in raw {
                    assert!(p.username.is_empty());
                    assert!(row.iter().any(|d| !d.estimate && p.x == d.x && p.y == d.y));
                }
                midpoint_peaks[s] = midpoint_peaks[s].max(half[s].iter().filter(|d| d.opacity > 0.5).count());
                if !f[i].visible { assert!(row.is_empty()); }
                if !continuous(f, i) { continue; }
                if i + 1 < f.len() && continuous(f, i + 1) {
                    let adjacent = run.playback[i - 1][s].len().min(run.playback[i + 1][s].len());
                    isolated_losses[s] += adjacent.saturating_sub(row.len());
                }
                for p in &run.playback[i - 1][s] {
                    if row.iter().any(|d| d.id == p.next_id) { continue; }
                    endings[s] += 1;
                    for j in i + 1..(i + 6).min(f.len()) {
                        if !continuous(f, j) { break; }
                        if run.playback[j][s].iter().any(|d| d.id == p.next_id) {
                            interruptions[s] += 1;
                            missing[s] += j - i;
                            break;
                        }
                    }
                }
            }
        }
        println!("paired HUD filled {filled:?}, interruptions {interruptions:?}, missing {missing:?}, midpoint peaks {midpoint_peaks:?}");
        println!("paired HUD complete {complete}, isolated count losses {isolated_losses:?}, endings {endings:?}");
        assert!(filled.iter().all(|n| *n > 0));
        assert_eq!(interruptions, [0; 2]);
        assert!(midpoint_peaks.iter().all(|n| *n <= 11));
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn saved_curve_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let dir = root.join("dist/runs");
        let run = load_run(&dir, id).unwrap();
        let f = &run.frames;
        let read = |file: &str| -> Cache {
            let bytes = std::fs::read(root.join("validation").join(file)).unwrap();
            serde_json::from_slice(&bytes).unwrap()
        };
        let old = read("native-joint-saved-cache.json");
        let new = read("curve-saved-cache.json");
        assert_eq!(new.source_crc, crc32fast::hash(&std::fs::read(dir.join(id).join("match_analysis.json")).unwrap()));
        assert_eq!(new.run, id);
        let before = prepare_with_cache(f, Some(&old));
        let after = prepare_with_cache(f, Some(&new));
        let mut delta = 0;
        let mut lost = 0;
        for i in 0..f.len() {
            let row = &after[i][new.side];
            assert!(row.len() <= 11);
            let mut ids = std::collections::HashSet::new();
            for p in row { assert!(ids.insert(p.id)); }
            for p in &before[i][new.side] {
                if !row.iter().any(|q| p.distance(*q) < 0.02) {
                    assert!(p.estimate, "Dropped measurement at {i}");
                    let nearest = row.iter().map(|q| p.distance(*q)).fold(f32::INFINITY, f32::min);
                    println!("Changed estimate {i} nearest {nearest}");
                    assert!(nearest < 1.6);
                    lost += 1;
                }
            }
            delta += row.len() as i32 - before[i][new.side].len() as i32;
        }
        let counts = |c: &Cache| prepare_ball(f, Some(c)).iter().filter(|s| s.point.is_some()).count();
        println!("Saved curve cache adds {delta} player locations, displaces {lost} estimates, ball {} to {}", counts(&old), counts(&new));
        assert!(delta > 0 && counts(&new) > counts(&old));
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn partial_joint_audit() {
        check_additions("centre-saved-cache.json", "partial-saved-cache.json", 3, 5);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn radar_edge_audit() {
        check_additions("partial-saved-cache.json", "edge-saved-cache.json", 2, 12);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn colour_peak_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("dist/runs"), id).unwrap();
        let f = &run.frames;
        let read = |file: &str| -> Cache {
            serde_json::from_slice(&std::fs::read(root.join("validation").join(file)).unwrap()).unwrap()
        };
        let old = read("edge-saved-cache.json");
        let new = read("peak-saved-cache.json");
        assert_eq!(new.source_crc, old.source_crc);
        assert_eq!(new.spans.len(), old.spans.len()+1);
        let path = new.spans.last().unwrap();
        assert_eq!((path.start, path.points.len()), (709,24));
        let before = prepare_with_cache(f, Some(&old));
        let after = prepare_with_cache(f, Some(&new));
        for (i,(a,b)) in before.iter().zip(&after).enumerate() {
            for s in 0..2 {
                let added = s==new.side && (710..732).contains(&i);
                assert_eq!(b[s].len(),a[s].len()+usize::from(added), "frame {i}");
                assert!(b[s].len()<=11);
                for p in &a[s] {
                    assert!(b[s].iter().any(|q| p.id==q.id && p.distance(*q)<0.001 && p.estimate==q.estimate));
                }
            }
            if !(709..=732).contains(&i) { continue; }
            let [x,y] = path.points[i-709];
            let mut hits = b[new.side].iter().filter(|d| (d.x-x).hypot(d.y-y)<0.02);
            let d = hits.next().unwrap();
            assert!(hits.next().is_none() && d.opacity==1.);
            if i==732 { continue; }
            for u in [0.1,0.25,0.5,0.75,0.9] {
                let mid = sample(f,&after,i,f[i].t+u*(f[i+1].t-f[i].t));
                assert_eq!(mid[new.side].iter().filter(|p| p.id==d.id && p.opacity==1.).count(),1);
            }
        }
    }

    fn check_additions(previous: &str, updated: &str, count: usize, expected: i32) {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let dir = root.join("dist/runs");
        let run = load_run(&dir, id).unwrap();
        let read = |file: &str| -> Cache {
            let bytes = std::fs::read(root.join("validation").join(file)).unwrap();
            serde_json::from_slice(&bytes).unwrap()
        };
        let old = read(previous);
        let new = read(updated);
        assert_eq!(new.source_crc, crc32fast::hash(&std::fs::read(dir.join(id).join("match_analysis.json")).unwrap()));
        assert_eq!(new.run, id);
        let before = prepare_with_cache(&run.frames, Some(&old));
        let after = prepare_with_cache(&run.frames, Some(&new));
        let mut delta = 0;
        for (i,(a,b)) in before.iter().zip(&after).enumerate() {
            for s in 0..2 {
                let row = &b[s];
                assert!(row.len() <= 11);
                let mut ids = std::collections::HashSet::new();
                for p in row { assert!(ids.insert(p.id)); }
                for p in &a[s] {
                    let dist = row.iter().map(|q| p.distance(*q)).fold(f32::INFINITY,f32::min);
                    if dist>=0.02 {
                        println!("Changed {i} estimated {} nearest {dist}",p.estimate);
                        assert!(p.estimate && dist<1.6);
                    }
                }
                delta += row.len() as i32 - a[s].len() as i32;
            }
        }
        println!("Partial new locations {delta}");
        for path in new.joint.iter().skip(old.joint.len()) {
            let supported = (0..path.points.len()-1).filter(|&j| {
                after[path.start+j][new.side].iter().any(|q| Some(q.id)==path.last && q.estimate)
            }).count();
            println!("Partial {} supported {supported}",path.start);
            assert_eq!(supported,path.points.len()-1);
        }
        assert_eq!(new.joint.len(),old.joint.len()+count);
        assert_eq!(delta,expected);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn centre_curve_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let dir = root.join("dist/runs");
        let run = load_run(&dir, id).unwrap();
        let read = |file: &str| -> Cache {
            let bytes = std::fs::read(root.join("validation").join(file)).unwrap();
            serde_json::from_slice(&bytes).unwrap()
        };
        let old = read("icon-saved-cache.json");
        let new = read("centre-saved-cache.json");
        assert_eq!(new.source_crc, crc32fast::hash(&std::fs::read(dir.join(id).join("match_analysis.json")).unwrap()));
        assert_eq!(new.run, id);
        let before = prepare_with_cache(&run.frames, Some(&old));
        let after = prepare_with_cache(&run.frames, Some(&new));
        let mut delta = 0;
        for (i,(a,b)) in before.iter().zip(&after).enumerate() {
            for s in 0..2 {
                let row = &b[s];
                assert!(row.len() <= 11);
                let mut ids = std::collections::HashSet::new();
                for p in row { assert!(ids.insert(p.id)); }
                for p in &a[s] {
                    if !row.iter().any(|q| p.distance(*q)<0.02) {
                        let dist = row.iter().map(|q| p.distance(*q)).fold(f32::INFINITY,f32::min);
                        println!("Changed point at {i} estimated {} nearest {dist}",p.estimate);
                        assert!(p.estimate && dist<1.6);
                    }
                }
                delta += row.len() as i32 - a[s].len() as i32;
            }
        }
        println!("Centre curve new locations {delta}");
        for start in [2325,2348,3115] {
            let path = new.joint.iter().find(|p| p.start == start).unwrap();
            let supported = (1..path.points.len()-1).filter(|&j| {
                after[start+j][new.side].iter().any(|q| Some(q.id)==path.first && q.estimate)
            }).count();
            println!("Centre path {start} filled {supported}");
            assert_eq!(supported,path.points.len()-2);
        }
        assert_eq!(delta,54);
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn icon_overlap_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let dir = root.join("dist/runs");
        let run = load_run(&dir, id).unwrap();
        let read = |file: &str| -> Cache {
            let bytes = std::fs::read(root.join("validation").join(file)).unwrap();
            serde_json::from_slice(&bytes).unwrap()
        };
        let old = read("curve-saved-cache.json");
        let new = read("icon-saved-cache.json");
        assert_eq!(new.source_crc, crc32fast::hash(&std::fs::read(dir.join(id).join("match_analysis.json")).unwrap()));
        assert_eq!(new.run, id);
        let before = prepare_with_cache(&run.frames, Some(&old));
        let after = prepare_with_cache(&run.frames, Some(&new));
        let mut delta = 0;
        for (i,(a,b)) in before.iter().zip(&after).enumerate() {
            for s in 0..2 {
                let row = &b[s];
                assert!(row.len() <= 11);
                let mut ids = std::collections::HashSet::new();
                for p in row { assert!(ids.insert(p.id)); }
                for p in &a[s] {
                    assert!(row.iter().any(|q| p.distance(*q)<0.02), "Lost point at {i}");
                }
                if row.len() != a[s].len() {
                    assert!(s==new.side && ((4788..4798).contains(&i) || (5294..5299).contains(&i)));
                    delta += row.len() - a[s].len();
                }
            }
        }
        for pair in [None, Some(-1), Some(12345)] {
            let mut invalid = read("icon-saved-cache.json");
            invalid.joint.iter_mut().find(|p| p.start == 4787).unwrap().camera_pair = pair;
            let rejected = prepare_with_cache(&run.frames, Some(&invalid));
            assert_eq!(rejected[4788][new.side].len(), before[4788][new.side].len());
        }
        assert_eq!(delta,13);
        println!("New locations under icon {delta}");
        for start in [4787,5293] {
            let path = new.joint.iter().find(|p| p.start == start).unwrap();
            for (j,p) in path.points.iter().enumerate() {
                let i = start+j;
                let tolerance = if matches!(i,4789|4790) { 0.6 } else { 0.02 };
                let count = after[i][new.side].iter()
                    .filter(|q| (q.x-p[0]).hypot(q.y-p[1]) < tolerance).count();
                assert_eq!(count,1,"Missing or duplicate at {}",start+j);
            }
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn native_joint_audit() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        for (dir, tag) in [
            ("dist/runs", "saved"),
            ("validation/joint-worker", "worker"),
            ("validation/colour-worker", "colour"),
        ] {
            let folder = root.join(dir);
            let run = load_run(&folder, id).unwrap();
            let f = &run.frames;
            let file = root.join(format!("validation/native-joint-{tag}-cache.json"));
            let mut cache: Cache = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
            assert_eq!(
                cache.source_crc,
                crc32fast::hash(
                    &std::fs::read(folder.join(id).join("match_analysis.json")).unwrap()
                )
            );
            let after = prepare_with_cache(f, Some(&cache));
            if tag == "saved"
                && root
                    .join("dist/playback-cache")
                    .join(format!("{id}.json"))
                    .is_file()
            {
                let active = load_cache(&folder, id, cache.source_crc, &mut f.clone()).unwrap();
                if !active.joint.is_empty() {
                    let upgraded;
                    let reference = if active.joint.len() == cache.joint.len() {
                        &after
                    } else {
                        let file = root.join(if active.spans.iter().any(|p| p.start==709 && p.id==215 && p.end_id==Some(222)) {
                            "validation/peak-saved-cache.json"
                        } else if active.joint.iter().any(|p| p.start==406 && p.points.len()==11) {
                            "validation/edge-saved-cache.json"
                        } else if active.joint.iter().any(|p| p.start==3454 && p.points.len()==8) {
                            "validation/partial-saved-cache.json"
                        } else if active.joint.iter().any(|p| p.start==3115 && p.points.len()==59) {
                            "validation/centre-saved-cache.json"
                        } else if active.joint.iter().any(|p| p.camera_pair.is_some()) {
                            "validation/icon-saved-cache.json"
                        } else {
                            "validation/curve-saved-cache.json"
                        });
                        let expected: Cache = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
                        assert_eq!(active.joint.len(), expected.joint.len());
                        upgraded = prepare_with_cache(f, Some(&expected));
                        &upgraded
                    };
                    for (expected, actual) in reference.iter().zip(&run.playback) {
                        for s in 0..2 {
                            assert_eq!(expected[s].len(), actual[s].len());
                            for (a, b) in expected[s].iter().zip(&actual[s]) {
                                assert_eq!(
                                    (a.id, a.next_id, a.x, a.y, a.estimate),
                                    (b.id, b.next_id, b.x, b.y, b.estimate)
                                );
                            }
                        }
                    }
                    println!(
                        "Saved cache agrees with loaded native replay at all {} samples",
                        f.len()
                    );
                }
            }
            let paths = std::mem::take(&mut cache.joint);
            let before = prepare_with_cache(f, Some(&cache));
            let side = cache.side;
            let mut additions = 0;
            let mut changes = 0;
            let mut pixels = [0; 2];
            let mut accepted = Vec::new();
            for i in 0..f.len() {
                assert_eq!(after[i][1 - side].len(), before[i][1 - side].len());
                let (a, b) = (&before[i][side], &after[i][side]);
                assert!(
                    b.len() <= 11 && a.len() <= b.len(),
                    "count {i} {} {}",
                    a.len(),
                    b.len()
                );
                let mut ids = std::collections::HashSet::new();
                for p in b {
                    assert!(ids.insert(p.id), "duplicate {i} {}", p.id);
                }
                additions += b.len() - a.len();
                for p in a.iter().filter(|p| !p.estimate) {
                    assert!(
                        b.iter().any(|q| q.x == p.x && q.y == p.y),
                        "lost observation {i} {}",
                        p.id
                    );
                }
            }
            for s in &paths {
                let id = s.first.or(s.last).unwrap();
                let a = s.start;
                let b = a + s.points.len() - 1;
                let filled = (a + usize::from(s.first.is_some())
                    ..=b - usize::from(s.last.is_some()))
                    .filter(|&i| after[i][side].iter().any(|p| p.id == id && p.estimate))
                    .count();
                if filled == 0 {
                    continue;
                }
                assert_eq!(
                    filled,
                    s.points.len() - usize::from(s.first.is_some()) - usize::from(s.last.is_some())
                );
                for i in a..b {
                    let dt = f[i + 1].t - f[i].t;
                    let p = *after[i][side].iter().find(|p| p.id == id).unwrap();
                    let q = neighbor(&after[i + 1][side], p, dt, true).unwrap();
                    if a == 2967 {
                        let mid = p.mix(q, 0.5);
                        for (j, state) in [&before, &after].into_iter().enumerate() {
                            let layer = sample(f, state, i, f[i].t + dt * 0.5);
                            let img = crate::pitch::render_radar_frame(
                                Some(&f[i]),
                                BallSample::default(),
                                Some(&layer),
                                &[],
                                &[],
                                false,
                                false,
                                None,
                                None,
                                &[],
                                452,
                                304,
                            )
                            .0;
                            let buf = img.to_rgba8().unwrap();
                            let x = (16. + mid.x * 4.).round() as usize;
                            let y = (16. + mid.y * 4.).round() as usize;
                            let shown = (y - 4..=y + 4).any(|v| {
                                (x - 4..=x + 4).any(|u| {
                                    let k = 4 * (452 * v + u);
                                    buf.as_bytes()[k..k + 3] == [229, 72, 77]
                                })
                            });
                            pixels[j] += usize::from(shown);
                        }
                    }
                    for t in [0.1, 0.5, 0.9] {
                        let layer = sample(f, &after, i, f[i].t + dt * t);
                        let mut dots = layer[side].iter().filter(|v| v.id == id || v.id == q.id);
                        let d = dots.next().unwrap();
                        assert!(dots.next().is_none() && d.opacity == 1.);
                        assert!(d.distance(p.mix(q, t as f32)) < 0.001);
                    }
                }
                changes += filled;
                accepted.push(a);
            }
            println!(
                "{tag} paths {} accepted {:?} estimates {changes} new {additions}",
                paths.len(),
                accepted
            );
            assert!(accepted.contains(&2967));
            if tag == "colour" {
                assert!(accepted.contains(&799));
            }
            println!("{tag} RCB midpoints with full-strength pixels {pixels:?}");
            assert!(pixels[1] > pixels[0]);
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn visibility_audit() {
        for (dir, id) in [
            ("dist/runs", "auto_1658021_atlantico_cf_vs_siege_at_4970"),
            (
                "validation/visibility-worker",
                "auto_1658021_atlantico_cf_vs_siege_at_4970",
            ),
            (
                "validation/opposing-integrated",
                "auto_1664581_noir_nexo_vs_acg_prolific",
            ),
        ] {
            let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join(dir);
            let run = load_run(&root, id).unwrap();
            let f = &run.frames;
            let layers = &run.playback;
            let (mut steps, mut dim, mut hidden, mut duplicates, mut jumps, mut endings) =
                (0, 0, 0, 0, 0, 0);
            let mut short = [0; 4];
            let mut reasons = [0; 6];
            for i in 1..f.len() {
                if !continuous(f, i) {
                    continue;
                }
                let dt = f[i].t - f[i - 1].t;
                let tests = [0.1, 0.25, 0.49, 0.5, 0.51, 0.75, 0.9]
                    .map(|u| sample(f, layers, i - 1, f[i - 1].t + u * dt));
                for s in 0..2 {
                    for d in &layers[i - 1][s] {
                        if d.id < 0 {
                            continue;
                        }
                        let Some(q) = layers[i][s].iter().find(|q| q.id == d.next_id) else {
                            endings += 1;
                            for j in i + 1..(i + 5).min(f.len()) {
                                if !continuous(f, j) {
                                    break;
                                }
                                if layers[j][s].iter().any(|q| q.id == d.id) {
                                    short[j - i - 1] += 1;
                                    if j == i + 1 {
                                        let q =
                                            *layers[j][s].iter().find(|q| q.id == d.id).unwrap();
                                        let mid = d.mix(q, 0.5);
                                        let row = &layers[i][s];
                                        let why = if d.estimate || q.estimate {
                                            0
                                        } else if d.distance(q)
                                            > 1.1 + 12. * (f[j].t - f[i - 1].t) as f32
                                        {
                                            1
                                        } else if row.len() >= 11 {
                                            2
                                        } else if row.iter().any(|v| v.distance(mid) < 1.6) {
                                            3
                                        } else if d.keeper != q.keeper {
                                            4
                                        } else {
                                            5
                                        };
                                        reasons[why] += 1;
                                    }
                                    break;
                                }
                            }
                            continue;
                        };
                        steps += 1;
                        if neighbor(&layers[i][s], *d, dt, true).is_none() {
                            jumps += 1;
                        }
                        let mut low = 1.0_f32;
                        for layer in &tests {
                            let mut hits = layer[s].iter().filter(|v| v.id == d.id || v.id == q.id);
                            low = low.min(hits.next().map_or(0., |p| p.opacity));
                            if hits.next().is_some() {
                                duplicates += 1;
                            }
                        }
                        dim += usize::from(low < 0.99);
                        hidden += usize::from(low < 0.01);
                    }
                }
            }
            println!("{dir}: {steps} pairs dim {dim} invisible {hidden} duplicate {duplicates} discontinuities {jumps} endings {endings} short returns {short:?}");
            println!("One missing sample [estimate, jump, full, crowd, keeper, other] {reasons:?}");
            assert!(steps > 10000);
            assert_eq!((dim, hidden, duplicates), (0, 0, 0));
        }
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn continuity_audit() {
        for (dir, id) in [
            ("dist/runs", "auto_1658021_atlantico_cf_vs_siege_at_4970"),
            (
                "validation/paired-worker",
                "auto_1658021_atlantico_cf_vs_siege_at_4970",
            ),
            (
                "validation/opposing-integrated",
                "auto_1664581_noir_nexo_vs_acg_prolific",
            ),
        ] {
            let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join(dir);
            let run = load_run(&root, id).unwrap();
            let f = &run.frames;
            let l = &run.playback;
            let crc =
                crc32fast::hash(&std::fs::read(root.join(id).join("match_analysis.json")).unwrap());
            let cache = load_cache(&root, id, crc, &mut f.clone());
            let baseline = prepare_layers(f, cache.as_ref(), false);
            for side in 0..2 {
                let mut endings = [0; 2];
                let mut handoffs = 0;
                let mut pixels = [0; 2];
                let mut examples = Vec::new();
                for i in 1..f.len() {
                    if !continuous(f, i) {
                        continue;
                    }
                    let dt = f[i].t - f[i - 1].t;
                    for (n, state) in [&baseline, l].into_iter().enumerate() {
                        endings[n] += state[i - 1][side]
                            .iter()
                            .filter(|d| {
                                d.id >= 0 && neighbor(&state[i][side], **d, dt, true).is_none()
                            })
                            .count();
                    }
                    assert_eq!(l[i - 1][side].len(), baseline[i - 1][side].len());
                    for (p, old) in l[i - 1][side].iter().zip(&baseline[i - 1][side]) {
                        assert_eq!((p.x, p.y, p.id), (old.x, old.y, old.id));
                        if p.next_id == old.next_id {
                            continue;
                        }
                        let q = neighbor(&l[i][side], *p, dt, true).unwrap();
                        handoffs += 1;
                        if examples.len() < 3 {
                            examples.push((i, p.id, q.id));
                        }
                        for n in 1..10 {
                            let t = f[i - 1].t + dt * n as f64 / 10.;
                            let layer = sample(f, l, i - 1, t);
                            let mut dots =
                                layer[side].iter().filter(|d| d.id == p.id || d.id == q.id);
                            let d = dots.next().unwrap();
                            assert!(dots.next().is_none() && d.opacity == 1.);
                            assert!(d.distance(p.mix(q, n as f32 / 10.)) < 0.001);
                        }
                        if dir == "dist/runs" {
                            let mid = p.mix(q, 0.5);
                            for (n, state) in [&baseline, l].into_iter().enumerate() {
                                let layer = sample(f, state, i - 1, f[i - 1].t + dt * 0.5);
                                let img = crate::pitch::render_radar_frame(
                                    Some(&f[i - 1]),
                                    BallSample::default(),
                                    Some(&layer),
                                    &[],
                                    &[],
                                    false,
                                    false,
                                    None,
                                    None,
                                    &[],
                                    452,
                                    304,
                                )
                                .0;
                                let buf = img.to_rgba8().unwrap();
                                let x = (16. + mid.x * 4.).round() as usize;
                                let y = (16. + mid.y * 4.).round() as usize;
                                let target = match (side, p.keeper) {
                                    (0, false) => [59, 130, 246],
                                    (0, true) => [23, 52, 128],
                                    (_, false) => [229, 72, 77],
                                    (_, true) => [127, 29, 29],
                                };
                                let solid = (y - 4..=y + 4).any(|v| {
                                    (x - 4..=x + 4).any(|u| {
                                        let k = 4 * (452 * v + u);
                                        buf.as_bytes()[k..k + 3] == target
                                    })
                                });
                                pixels[n] += usize::from(solid);
                            }
                        }
                    }
                }
                println!("{dir} {side} endings {endings:?} joined {handoffs} solid midpoint pixels {pixels:?} examples {examples:?}");
                assert_eq!(endings[0] - endings[1], handoffs);
                if dir == "dist/runs" {
                    assert!(handoffs >= 50 && pixels[1] > pixels[0]);
                }
            }
        }
    }

    #[test]
    fn joint_recovery_checks_bounds_and_protects_raw_markers() {
        let mut f: Vec<_> = (0..7).map(|i| frame(i, None)).collect();
        f[0] = frame(0, Some(12.));
        let path = || Joint {
            start: 0,
            first: Some(5),
            last: None,
            agreement: vec![2, 6],
            follow: None,
            camera_pair: None,
            points: (0..7).map(|i| [12. + i as f32, 20.]).collect(),
        };
        let mut cache = Cache {
            schema: 1,
            anonymous: vec![],
            source_crc: 0,
            run: "test".into(),
            side: 0,
            count: 7,
            cuts: vec![],
            spans: vec![],
            balls: vec![],
            ball_stops: vec![],
            joint: vec![path()],
        };
        for direction in [false, true] {
            let mut rows = f.clone();
            let s = &mut cache.joint[0];
            if direction {
                rows.reverse();
                for (i, p) in rows.iter_mut().enumerate() {
                    p.t = i as f64 / 6.;
                }
                s.first = None;
                s.last = Some(5);
                s.agreement = vec![0, 4];
                s.points.reverse();
            }
            let l = prepare_with_cache(&rows, Some(&cache));
            assert!(l.iter().all(|r| r[0].len() == 1));
            assert_eq!(l.iter().filter(|r| r[0][0].estimate).count(), 6);
            assert_eq!(rows.iter().filter(|r| r.home.is_empty()).count(), 6);
        }
        for case in 0..9 {
            cache.joint[0] = path();
            let s = &mut cache.joint[0];
            let mut rows = f.clone();
            match case {
                0 => rows[4].cut = true,
                1 => rows[4].visible = false,
                2 => s.points[4][1] = f32::NAN,
                3 => s.points[0][0] = 13.,
                4 => s.agreement = vec![2, 5],
                5 => s.points[3][0] = 65.,
                6 => s.agreement = vec![6, 6],
                7 => rows[3].home.push(TrackDot {
                    tid: 7,
                    x: 15.,
                    username: "Other".into(),
                    ..f[0].home[0].clone()
                }),
                _ => s.start = usize::MAX,
            }
            assert!(
                prepare_with_cache(&rows, Some(&cache))[1][0].is_empty(),
                "case {case}"
            );
        }
    }

    #[test]
    fn alternating_ids_require_isolated_consistent_observations() {
        let mut f: Vec<_> = (0..5).map(|i| frame(i, Some(12. + i as f32))).collect();
        for i in [1, 3] {
            f[i].home[0].tid = 7;
        }
        let layers = prepare(&f);
        for i in 0..4 {
            let at = sample(&f, &layers, i, (i as f64 + 0.5) / 6.);
            assert_eq!(at[0].len(), 1);
            assert!((at[0][0].x - 12.5 - i as f32).abs() < 0.001);
            assert_eq!(at[0][0].opacity, 1.);
            assert_eq!(layers[i][0][0].id, f[i].home[0].tid);
        }
        for case in 0..8 {
            let mut rows = f.clone();
            match case {
                0 => rows[1].cut = true,
                1 => rows[2].visible = false,
                2 => rows[4].home[0].username = "A".into(),
                3 => rows[3].home[0].username = "B".into(),
                4 => rows[1].home[0].is_gk = true,
                5 => rows[1].home[0].y += 2.,
                6 => rows[1].home.push(TrackDot {
                    tid: 9,
                    ..f[1].home[0].clone()
                }),
                _ => rows[4].home.push(TrackDot {
                    tid: 7,
                    x: 60.,
                    ..f[1].home[0].clone()
                }),
            }
            assert_eq!(prepare(&rows)[0][0][0].next_id, 5, "case {case}");
        }
    }

    #[test]
    fn anonymous_handoff_rejects_conflicts() {
        let mut f: Vec<_> = (0..6).map(|i| frame(i, Some(12. + i as f32))).collect();
        for row in &mut f[3..] {
            row.home[0].tid = 7;
        }
        let l = prepare(&f);
        assert_eq!(l[2][0][0].next_id, 7);
        assert_eq!(f[2].home[0].tid, 5);
        for case in 0..9 {
            let mut rows = f.clone();
            match case {
                0 => rows[3].cut = true,
                1 => rows[1].visible = false,
                2 => rows[0].home[0].username = "A".into(),
                3 => rows[5].home[0].username = "B".into(),
                4 => rows[3].home[0].is_gk = true,
                5 => rows[4].home[0].x = 13.,
                6 => rows[3].home.push(TrackDot {
                    tid: 9,
                    ..f[3].home[0].clone()
                }),
                7 => rows[2].home.push(TrackDot {
                    tid: 8,
                    ..f[2].home[0].clone()
                }),
                _ => rows[3].home[0].x = 35.,
            }
            assert_eq!(prepare(&rows)[2][0][0].next_id, 5, "case {case}");
        }
    }

    fn frame(i: usize, x: Option<f32>) -> TrackFrame {
        TrackFrame {
            t: i as f64 / 6.,
            home: x
                .into_iter()
                .map(|x| TrackDot {
                    tid: 5,
                    x,
                    y: 20.,
                    is_gk: false,
                    username: String::new(),
                })
                .collect(),
            away: vec![],
            ball: None,
            stagger_m: 0.,
            rest_def: 0,
            visible: true,
            cut: false,
        }
    }
    #[test]
    fn ball_playback_respects_cuts_contacts_and_raw() {
        let mut f: Vec<_> = (0..6).map(|i| frame(i, None)).collect();
        f[0].ball = Some((10., 20.));
        f[2].ball = Some((12., 20.));
        f[3].ball = Some((13., 20.));
        f[4].ball = Some((14., 20.));
        f[4].cut = true;
        f[5].ball = Some((60., 20.));
        let mut cache = Cache {
            schema: 1,
            joint: vec![],
            anonymous: vec![],
            source_crc: 0,
            run: "test".into(),
            side: 0,
            count: 6,
            cuts: vec![],
            spans: vec![],
            balls: vec![(1, [11., 20.]), (2, [70., 20.])],
            ball_stops: vec![2],
        };
        let layer = prepare_ball(&f, Some(&cache));
        let mid = ball_at(&f, &layer, 0, 1. / 12., true).0;
        assert!(mid.estimated);
        assert_eq!(mid.point, Some((10.5, 20.)));
        assert_eq!(ball_at(&f, &layer, 1, 0.25, true).0.point, Some((11., 20.)));
        assert_eq!(ball_at(&f, &layer, 2, 0.4, true).0.point, f[2].ball);
        assert_eq!(ball_at(&f, &layer, 1, 0.25, false).0.point, None);
        assert_eq!(ball_at(&f, &layer, 2, 0.4, false).1.len(), 1);
        for i in [4, 5] {
            assert_eq!(ball_at(&f, &layer, i, f[i].t, true).1.len(), 1);
        }
        cache.balls[0].1 = [45., 20.];
        assert_eq!(prepare_ball(&f, Some(&cache))[1].point, None);
        cache.balls[0].1 = [f32::NAN, 20.];
        assert_eq!(prepare_ball(&f, Some(&cache))[1].point, None);
    }
    #[test]
    fn path_change_is_atomic_and_display_only() {
        let mut f = [
            frame(0, Some(12.)),
            frame(1, None),
            frame(2, Some(25.)),
            frame(3, Some(15.)),
        ];
        let mut span = Span {
            end_id: None,
            id: 5,
            start: 0,
            points: vec![[12., 20.], [13., 20.], [14., 20.], [15., 20.]],
            replaced: vec![2],
        };
        let mut layers = prepare(&f);
        f[2].cut = true;
        assert!(!apply_span(&f, &mut layers, 0, &span, &[]));
        f[2].cut = false;
        span.points[2][0] = 34.;
        assert!(!apply_span(&f, &mut layers, 0, &span, &[]));
        assert!(layers[1][0].is_empty());
        span.points[2][0] = 14.;
        assert!(apply_span(&f, &mut layers, 0, &span, &[]));
        assert_eq!(layers[1][0][0].x, 13.);
        assert_eq!(layers[2][0][0].x, 14.);
        assert!(layers[2][0][0].estimate);
        assert_eq!(f[2].home[0].x, 25.);
    }
    #[test]
    fn distinct_endpoints_link_only_during_playback() {
        let mut f = [frame(0, Some(12.)), frame(1, None), frame(2, Some(14.))];
        f[2].home[0].tid = 8;
        let span = Span {
            id: 5,
            end_id: Some(8),
            start: 0,
            points: vec![[12., 20.], [13., 20.], [14., 20.]],
            replaced: vec![],
        };
        let cache = Cache {
            schema: 1,
            joint: vec![],
            anonymous: vec![],
            source_crc: 0,
            run: "fixture".into(),
            side: 0,
            count: 3,
            cuts: vec![],
            balls: vec![],
            ball_stops: vec![],
            spans: vec![span],
        };
        let layer = prepare_with_cache(&f, Some(&cache));
        let mid = sample(&f, &layer, 1, 0.25);
        assert_eq!(mid[0].len(), 1);
        assert_eq!(mid[0][0].x, 13.5);
        assert_eq!(mid[0][0].opacity, 1.);
        assert_eq!(f[2].home[0].tid, 8);
        assert!(f[1].home.is_empty());
        f[0].home[0].username = "A".into();
        f[2].home[0].username = "B".into();
        assert!(prepare_with_cache(&f, Some(&cache))[1][0].is_empty());
    }
    #[test]
    fn bounded_interpolation() {
        let f = [frame(0, Some(12.)), frame(1, None), frame(2, Some(14.))];
        let l = prepare(&f);
        assert!(f[1].home.is_empty());
        assert!(l[1][0][0].estimate);
        assert_eq!(l[1][0][0].x, 13.);
        assert_eq!(sample(&f, &l, 0, 1. / 12.)[0][0].x, 12.5);
        for case in 0..6 {
            let mut rows = f.clone();
            match case {
                0 => rows[1].cut = true,
                1 => rows[1].visible = false,
                2 => rows[2].home[0].tid = 6,
                3 => rows[2].home[0].x = 71.,
                4 => rows[2].t = 2.,
                _ => {
                    rows[0].home[0].username = "A".into();
                    rows[2].home[0].username = "B".into();
                }
            }
            assert!(prepare(&rows)[1][0].is_empty());
        }
    }
    #[test]
    fn broken_link_never_draws_two_copies_or_an_invented_run() {
        let f = [frame(0, Some(12.)), frame(1, Some(65.))];
        let l = prepare(&f);
        for n in 0..=20 {
            let at = sample(&f, &l, 0, f[1].t * n as f64 / 20.);
            assert_eq!(at[0].len(), 1);
            let d = at[0][0];
            assert_eq!(d.x, if n < 10 { 12. } else { 65. });
            assert_eq!(d.opacity, 1.);
        }
    }
    #[test]
    fn fade_between_samples() {
        let f = [frame(0, None), frame(1, Some(13.)), frame(2, None)];
        let l = prepare(&f);
        let d = sample(&f, &l, 0, 1. / 12.)[0][0];
        assert_eq!(d.opacity, 0.5);
        assert_eq!(l[1][0][0].opacity, 1.);
        assert_eq!(sample(&f, &l, 1, 0.25)[0][0].opacity, d.opacity);
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn paired_worker_run() {
        let root =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation/paired-worker");
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root, id).unwrap();
        let base = prepare(&run.frames);
        let mut extra = 0;
        for (i, frame) in run.playback.iter().enumerate() {
            for side in 0..2 {
                assert!(frame[side].len() <= 11);
                for dot in &frame[side] {
                    if !base[i][side].iter().any(|q| q.id == dot.id) {
                        assert!(dot.estimate);
                        extra += 1;
                    }
                }
            }
        }
        println!("Automatic worker added {extra} estimates");
        assert!(extra > 0);
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn real_ball_motion() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        for (dir, cache_dir) in [
            ("dist/runs", "validation/ball-motion/runs"),
            (
                "validation/ball-motion-worker",
                "validation/ball-motion-worker",
            ),
        ] {
            let run = load_run(&root.join(dir), id).unwrap();
            let raw = std::fs::read(run.run_dir.join("match_analysis.json")).unwrap();
            let mut frames = run.frames.clone();
            let cache = load_cache(
                &root.join(cache_dir),
                id,
                crc32fast::hash(&raw),
                &mut frames,
            )
            .unwrap();
            let balls = prepare_ball(&frames, Some(&cache));
            let mut added = 0;
            let mut before = 0;
            let mut after = 0;
            for (i, f) in frames.iter().enumerate() {
                if balls[i].estimated {
                    assert!(f.ball.is_none() && balls[i].point.is_some());
                    assert!(continuous(&frames, i));
                    added += 1;
                } else {
                    assert_eq!(f.ball, balls[i].point);
                }
                if continuous(&frames, i) {
                    if frames[i - 1].ball.is_some() && f.ball.is_none() {
                        before += 1;
                    }
                    if balls[i - 1].point.is_some() && balls[i].point.is_none() {
                        after += 1;
                    }
                }
                let (raw, _) = ball_at(&frames, &balls, i, f.t, false);
                assert_eq!(raw.point, f.ball);
                let (display, trail) = ball_at(&frames, &balls, i, f.t + 0.08, true);
                assert_eq!(display.point.is_some(), !trail.is_empty());
                assert!(trail.iter().all(|(x, y)| x.is_finite() && y.is_finite()));
            }
            println!("{dir} added {added} ball positions, interruptions {before} to {after}");
            assert!(added > 0 && after <= before);
        }
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn saved_marker_witness() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("dist/runs"), id).unwrap();
        let raw = std::fs::read(run.run_dir.join("match_analysis.json")).unwrap();
        let mut frames = run.frames.clone();
        let crc = crc32fast::hash(&raw);
        let old = load_cache(
            &root.join("validation/ball-motion/runs"),
            id,
            crc,
            &mut frames,
        )
        .unwrap();
        let new = load_cache(&root.join("validation/witness/runs"), id, crc, &mut frames).unwrap();
        assert_eq!(old.cuts, new.cuts);
        assert_eq!(old.balls, new.balls);
        let side = old.side;
        let before = prepare_layers(&frames, Some(&old), true);
        let after = prepare_layers(&frames, Some(&new), true);
        let mut extra = 0;
        let mut changed = 0;
        let mut links = vec![];
        for (i, row) in after.iter().enumerate() {
            let group = &row[side];
            let prior = &before[i][side];
            assert!(group.len() <= 11);
            for p in prior {
                let q = group
                    .iter()
                    .find(|q| q.id == p.id)
                    .unwrap_or_else(|| panic!("Lost visible marker {i} {p:?} {group:?}"));
                if !p.estimate {
                    assert!(!q.estimate && p.distance(*q) == 0.);
                } else if p.distance(*q) > 0.1 {
                    changed += 1;
                }
            }
            extra += group.len() - prior.len();
            for p in group.iter().filter(|p| p.next_id != p.id && p.estimate) {
                if prior.iter().any(|q| q.id == p.id && q.next_id == p.next_id) {
                    continue;
                }
                links.push((i, p.id, p.next_id));
                for j in 1..10 {
                    let t = frames[i].t + (frames[i + 1].t - frames[i].t) * j as f64 / 10.;
                    let dots = sample(&frames, &after, i, t);
                    let mut hits = dots[side]
                        .iter()
                        .filter(|q| q.id == p.id || q.id == p.next_id);
                    assert_eq!(hits.next().unwrap().opacity, 1.);
                    assert!(hits.next().is_none());
                }
            }
        }
        println!("New locations {extra}, changed estimates {changed}, extra links {links:?}");
        assert!(extra > 0 && links.contains(&(1081, 323, 326)));
    }

    #[test]
    #[ignore = "requires local fixture archive"]
    fn saved_camera_cache() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("dist/runs"), id).unwrap();
        let raw = std::fs::read(run.run_dir.join("match_analysis.json")).unwrap();
        let mut frames = run.frames.clone();
        let cache = load_cache(
            &root.join("validation/camera-paths/runs"),
            id,
            crc32fast::hash(&raw),
            &mut frames,
        )
        .unwrap();
        // Isolate links supplied by the camera cache. The continuity audit
        // separately exercises the combined layers with adjacent handoffs.
        let layer = prepare_layers(&frames, Some(&cache), false);
        let links = layer
            .iter()
            .flat_map(|f| &f[cache.side])
            .filter(|p| p.id != p.next_id)
            .count();
        println!("Saved replay accepted {links} camera links");
        assert_eq!(links, 62);
        for (i, row) in layer.iter().enumerate() {
            let team = &row[cache.side];
            assert!(team.len() <= 11);
            for p in team.iter().filter(|p| p.id != p.next_id) {
                assert!(p.estimate);
                let mid = sample(&frames, &layer, i, (frames[i].t + frames[i + 1].t) / 2.);
                assert_eq!(
                    mid[cache.side]
                        .iter()
                        .filter(|q| q.id == p.id || q.id == p.next_id)
                        .count(),
                    1
                );
            }
        }
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn camera_replay() {
        let root =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("validation/cross-view-worker");
        let run = load_run(&root, "auto_1658021_atlantico_cf_vs_siege_at_4970").unwrap();
        let mut conflict = run.frames.clone();
        for p in &mut conflict[3565].away {
            if p.tid == 2151 {
                p.username = "another player".into();
            }
        }
        let raw = std::fs::read(run.run_dir.join("match_analysis.json")).unwrap();
        let cache = load_cache(
            &root,
            "auto_1658021_atlantico_cf_vs_siege_at_4970",
            crc32fast::hash(&raw),
            &mut conflict,
        )
        .unwrap();
        let refused = prepare_with_cache(&conflict, Some(&cache));
        assert!(refused[3565][1].iter().any(|d| d.id == 2151 && !d.estimate));
        assert!(!refused[3565][1].iter().any(|d| d.id == 1229));
        for i in 3554..3588 {
            assert!(!run.playback[i][1]
                .iter()
                .any(|p| matches!(p.id, 2151 | 2153 | 2157)));
            let dot = run.playback[i][1].iter().find(|p| p.id == 1229).unwrap();
            assert!(dot.estimate);
            let mid = sample(
                &run.frames,
                &run.playback,
                i,
                (run.frames[i].t + run.frames[i + 1].t) / 2.,
            );
            assert_eq!(
                mid[1]
                    .iter()
                    .filter(|p| p.id == 1229 || p.id == 1241)
                    .count(),
                1
            );
        }
        assert!(run.playback[3587][1]
            .iter()
            .any(|p| p.id == 1229 && p.next_id == 1241));
        assert!(run.playback[3588][1]
            .iter()
            .any(|p| p.id == 1241 && !p.estimate));
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn paired_replay() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR"));
        let id = "auto_1658021_atlantico_cf_vs_siege_at_4970";
        let run = load_run(&root.join("dist/runs"), id).unwrap();
        let raw = std::fs::read(run.run_dir.join("match_analysis.json")).unwrap();
        let mut frames = run.frames.clone();
        let crc = crc32fast::hash(&raw);
        let location = root.join("validation/runs");
        assert!(load_cache(&location, id, crc ^ 1, &mut frames).is_none());
        let cache = load_cache(&location, id, crc, &mut frames).unwrap();
        let old = prepare(&frames);
        let new = prepare_with_cache(&frames, Some(&cache));
        let mut changed = 0;
        let mut added = 0;
        let mut corrected = 0;
        for (i, row) in new.iter().enumerate() {
            let team = &row[cache.side];
            assert!(team.len() <= 11);
            for p in team.iter().filter(|p| p.estimate) {
                let prior = old[i][cache.side].iter().find(|q| q.id == p.id);
                if let Some(q) = prior {
                    if !q.estimate {
                        corrected += 1;
                    }
                    if p.distance(*q) > 0.1 {
                        changed += 1;
                    }
                } else {
                    added += 1;
                }
            }
            if i + 1 < frames.len() {
                let mid = sample(&frames, &new, i, (frames[i].t + frames[i + 1].t) / 2.);
                for group in mid {
                    for d in &group {
                        if d.id >= 0 {
                            assert_eq!(group.iter().filter(|p| p.id == d.id).count(), 1);
                        }
                    }
                }
            }
        }
        println!("Paired additional {added}, changed >10cm {changed}, corrected {corrected}");
        assert!(added > 0 && corrected > 0);
        let at = new[1499][1].iter().find(|p| p.id == 486).unwrap();
        assert!(at.estimate && (at.y - 24.057).abs() < 0.02);
    }
    #[test]
    #[ignore = "requires local fixture archive"]
    fn real_replay() {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("dist/runs");
        let run = load_run(&root, "auto_1658021_atlantico_cf_vs_siege_at_4970").unwrap();
        let mut missing = 0;
        let mut fixed = 0;
        let mut fills = 0;
        for i in 1..run.frames.len() - 1 {
            for s in 0..2 {
                let row = &run.playback[i][s];
                fills += row.iter().filter(|d| d.estimate).count();
                assert!(row.len() <= 11);
                if !continuous(&run.frames, i) || !continuous(&run.frames, i + 1) {
                    continue;
                }
                for p in &run.playback[i - 1][s] {
                    if p.estimate
                        || !run.playback[i + 1][s]
                            .iter()
                            .any(|q| q.id == p.id && !q.estimate)
                    {
                        continue;
                    }
                    if row.iter().any(|q| q.id == p.id && !q.estimate) {
                        continue;
                    }
                    missing += 1;
                    if row.iter().any(|q| q.id == p.id && q.estimate) {
                        fixed += 1;
                    }
                }
            }
        }
        println!(
            "Native samples {} missing single dots {} filled {} total fills {}",
            run.frames.len(),
            missing,
            fixed,
            fills
        );
        assert!(fixed > 0 && fills >= fixed);
    }
}
