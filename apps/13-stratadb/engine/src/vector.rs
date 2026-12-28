//! 向量检索：把所有向量放在一块连续内存里逐个比较（精确，不是近似）。
//! 本软件的规模是几千到几万条、每条 256 个数，逐个比较只要几毫秒；近似索引会漏掉候选，反而多一层不确定。

use std::collections::HashMap;

#[derive(Default)]
pub struct VectorIndex {
    dims: usize,
    keys: Vec<Vec<u8>>,
    data: Vec<f32>,
    place: HashMap<Vec<u8>, usize>,
}

/// 小端 f32 数组；长度不是 4 的倍数或含有 NaN / 无穷时返回 None。
pub fn decode(bytes: &[u8]) -> Option<Vec<f32>> {
    if bytes.is_empty() || bytes.len() % 4 != 0 {
        return None;
    }
    let v: Vec<f32> = bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
    v.iter().all(|x| x.is_finite()).then_some(v)
}

fn dot(a: &[f32], b: &[f32]) -> f32 {
    // 8 路分开累加：编译器可以自动向量化
    let mut acc = [0f32; 8];
    let (ca, cb) = (a.chunks_exact(8), b.chunks_exact(8));
    let rest: f32 = ca.remainder().iter().zip(cb.remainder()).map(|(x, y)| x * y).sum();
    for (x, y) in ca.zip(cb) {
        for i in 0..8 {
            acc[i] += x[i] * y[i];
        }
    }
    acc.iter().sum::<f32>() + rest
}

impl VectorIndex {
    pub fn len(&self) -> usize {
        self.keys.len()
    }

    pub fn is_empty(&self) -> bool {
        self.keys.is_empty()
    }

    /// 维数由第一条决定；维数不同的向量不收（返回 false）。
    pub fn put(&mut self, key: &[u8], v: &[f32]) -> bool {
        if self.keys.is_empty() {
            self.dims = v.len();
        }
        if v.len() != self.dims || v.is_empty() {
            return false;
        }
        if let Some(&i) = self.place.get(key) {
            self.data[i * self.dims..(i + 1) * self.dims].copy_from_slice(v);
        } else {
            self.place.insert(key.to_vec(), self.keys.len());
            self.keys.push(key.to_vec());
            self.data.extend_from_slice(v);
        }
        true
    }

    pub fn remove(&mut self, key: &[u8]) {
        let Some(i) = self.place.remove(key) else { return };
        let last = self.keys.len() - 1;
        self.keys.swap_remove(i);
        if i != last {
            self.data.copy_within(last * self.dims..(last + 1) * self.dims, i * self.dims);
            self.place.insert(self.keys[i].clone(), i);
        }
        self.data.truncate(last * self.dims);
    }

    /// 键以 `prefix` 开头的向量里，内积最大的 `k` 个，从大到小；相同时按键排序，结果固定。
    pub fn nearest(&self, prefix: &[u8], query: &[f32], k: usize) -> Vec<(&[u8], f32)> {
        if query.len() != self.dims || k == 0 {
            return Vec::new();
        }
        let mut found: Vec<(&[u8], f32)> = self
            .keys
            .iter()
            .enumerate()
            .filter(|(_, key)| key.starts_with(prefix))
            .map(|(i, key)| (key.as_slice(), dot(query, &self.data[i * self.dims..(i + 1) * self.dims])))
            .collect();
        found.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(b.0)));
        found.truncate(k);
        found
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::util::rng::Rng;

    #[test]
    fn put_replace_remove_nearest() {
        let mut ix = VectorIndex::default();
        assert!(ix.put(b"v:ja:1", &[1.0, 0.0, 0.0]));
        assert!(ix.put(b"v:ja:2", &[0.0, 1.0, 0.0]));
        assert!(ix.put(b"v:en:3", &[1.0, 0.0, 0.0]));
        assert!(!ix.put(b"v:ja:4", &[1.0, 0.0]));
        let near = ix.nearest(b"v:ja:", &[0.9, 0.1, 0.0], 5);
        assert_eq!(near.iter().map(|x| x.0).collect::<Vec<_>>(), [&b"v:ja:1"[..], b"v:ja:2"]);
        ix.remove(b"v:ja:1");
        ix.remove(b"v:ja:1");
        assert_eq!(ix.nearest(b"v:", &[0.9, 0.1, 0.0], 1)[0].0, b"v:en:3");
        ix.put(b"v:en:3", &[0.0, 0.0, 1.0]);
        assert_eq!(ix.nearest(b"v:", &[0.0, 0.0, 1.0], 1)[0].1, 1.0);
        assert!(ix.nearest(b"v:", &[1.0], 1).is_empty());
    }

    #[test]
    fn agrees_with_a_plain_map() {
        let mut r = Rng::new(7);
        let mut ix = VectorIndex::default();
        let mut plain: std::collections::BTreeMap<Vec<u8>, Vec<f32>> = Default::default();
        for _ in 0..3000 {
            let key = format!("k{}", r.next_u64() % 200).into_bytes();
            if r.next_u64() % 3 == 0 {
                ix.remove(&key);
                plain.remove(&key);
            } else {
                let v: Vec<f32> = (0..19).map(|_| (r.next_u64() % 1000) as f32 / 1000.0).collect();
                ix.put(&key, &v);
                plain.insert(key, v);
            }
        }
        let q: Vec<f32> = (0..19).map(|i| i as f32 / 19.0).collect();
        let mut want: Vec<(&[u8], f32)> = plain.iter().map(|(k, v)| (k.as_slice(), dot(&q, v))).collect();
        want.sort_by(|a, b| b.1.total_cmp(&a.1).then_with(|| a.0.cmp(b.0)));
        assert_eq!(ix.len(), plain.len());
        assert_eq!(ix.nearest(b"", &q, 1000), want);
    }

    #[test]
    fn broken_bytes() {
        assert!(decode(b"").is_none());
        assert!(decode(b"abc").is_none());
        assert!(decode(&f32::NAN.to_le_bytes()).is_none());
        assert_eq!(decode(&1.5f32.to_le_bytes()), Some(vec![1.5]));
    }
}
