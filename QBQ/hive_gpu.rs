//! Completed CUDA work by physical card. The rig and every card use the same
//! elapsed interval, including time spent waiting for other cards or the node.
use crate::telemetry::Pci;
use serde_json::{Value, json};
use std::io;
use std::path::Path;
use std::sync::Mutex;
use std::time::Duration;

#[derive(Default)]
pub(crate) struct GpuCounters(Mutex<Vec<Card>>);

struct Card {
    ordinal: usize,
    pci: Option<Pci>,
    hashes: u64,
    previous: u64,
}

impl GpuCounters {
    pub(crate) fn configure(&self, devices: &[(usize, Option<Pci>)]) {
        let mut cards = self.0.lock().unwrap();
        *cards = devices.iter().map(|&(ordinal, pci)| Card {
            ordinal, pci, hashes: 0, previous: 0,
        }).collect();
    }

    pub(crate) fn completed(&self, slot: usize, hashes: u64) {
        self.0.lock().unwrap()[slot].hashes += hashes;
    }

    pub(crate) fn sample(&self, elapsed: Duration) -> Vec<Value> {
        self.0.lock().unwrap().iter_mut().map(|card| {
            let count = card.hashes - card.previous;
            card.previous = card.hashes;
            json!({
                "index": card.ordinal,
                "pci_bus_id": card.pci.map(|(domain,bus,dev)| format!("{domain:08x}:{bus:02x}:{dev:02x}.0")),
                "hashes": card.hashes,
                "interval_hashes": count,
                "hashrate_hs": count as f64 / elapsed.as_secs_f64(),
            })
        }).collect()
    }
}

pub(crate) fn save(path: &Path, sample: &Value) -> io::Result<()> {
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, serde_json::to_vec(sample)?)?;
    std::fs::rename(tmp, path)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn unequal_cards_idle_and_restart() {
        let counts = GpuCounters::default();
        let devices = [(2, Some((0, 10, 0))), (0, Some((0, 4, 0)))];
        counts.configure(&devices);
        counts.completed(1, 200);
        counts.completed(0, 600);
        counts.completed(0, 100);
        let sample = counts.sample(Duration::from_secs(2));
        assert_eq!(sample[0]["index"], 2);
        assert_eq!(sample[0]["pci_bus_id"], "00000000:0a:00.0");
        assert_eq!(sample[0]["hashrate_hs"], 350.0);
        assert_eq!(sample[1]["hashrate_hs"], 100.0);
        counts.completed(1, 50);
        let next = counts.sample(Duration::from_secs(5));
        assert_eq!(next[0]["hashrate_hs"], 0.0);
        assert_eq!(next[1]["hashes"], 250);
        assert_eq!(next[1]["hashrate_hs"], 10.0);
        counts.configure(&devices);
        assert_eq!(counts.sample(Duration::from_secs(1))[1]["hashes"], 0);
    }
}
