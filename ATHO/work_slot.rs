// SPDX-License-Identifier: Apache-2.0
//! Bounded scheduling for independent GPU workers on one block template.
//! The high 8 bits select a rig, the next 8 a device. Slot zero is legacy.
pub(crate) fn interval(slot: u16) -> (u64, u64) {
    let first = u64::from(slot) << 48;
    (first, first | ((1_u64 << 48) - 1))
}

pub(crate) fn batch_size(start: u64, last: u64, requested: u64) -> Option<u64> {
    if requested == 0 || start > last {
        None
    } else {
        Some(requested.min((last - start).saturating_add(1)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn disjoint_ranges_include_every_boundary() {
        let mut next = 0u128;
        for slot in 0..=u16::MAX {
            let (start, end) = interval(slot);
            assert_eq!(u128::from(start), next);
            assert_eq!(end - start + 1, 1_u64 << 48);
            assert_eq!(batch_size(end - 2, end, 2_000_000), Some(3));
            assert_eq!(batch_size(end, end, 2_000_000), Some(1));
            if let Some(after) = end.checked_add(1) {
                assert_eq!(batch_size(after, end, 1), None);
            }
            next = u128::from(end) + 1;
        }
        assert_eq!(next, 1u128 << 64);
    }
    #[test]
    fn workers_use_separate_rig_and_device_numbers() {
        for index in 0..7 {
            let (start, end) = interval((4 << 8) | index);
            assert!(start > interval(0).1 && start > interval(1 << 8).1);
            assert_eq!(start >> 56, 4);
            assert_eq!((end >> 48) & 255, u64::from(index));
            assert_eq!(batch_size(start, end, 500_000), Some(500_000));
            assert_eq!(batch_size(start, end, 0), None);
        }
    }
}
