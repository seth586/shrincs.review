// Stack-cost harness for the ASK-017336 lift/normalization question.
// Replica of shrincsnet/rust-miniscript-dev @ 5365f5e14b8cd98ed564e226441faf93ed03565c
// (PIN-R4-net-miniscript): type shapes and function bodies copied verbatim from the
// pinned blobs (mr.rs Liftable for Mr L1121-1139, MrTree::height L782-786,
// semantic.rs Policy::normalized L359-434, primitives/threshold.rs Threshold L49-90),
// with MiniscriptKey replaced by a stub key. std-only; compiled standalone with rustc.
use std::sync::Arc;
use std::thread;

#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Threshold<T, const MAX: usize> {
    k: usize,
    inner: Vec<T>,
}

impl<T, const MAX: usize> Threshold<T, MAX> {
    pub fn new(k: usize, inner: Vec<T>) -> Result<Self, String> {
        if k == 0 || k > inner.len() || (MAX > 0 && inner.len() > MAX) {
            Err(format!("threshold error k={} n={}", k, inner.len()))
        } else {
            Ok(Threshold { k, inner })
        }
    }
    pub fn or(left: T, right: T) -> Self {
        debug_assert!(MAX == 0 || MAX > 1);
        Threshold { k: 1, inner: vec![left, right] }
    }
    pub fn n(&self) -> usize { self.inner.len() }
    pub fn k(&self) -> usize { self.k }
    pub fn iter(&self) -> std::slice::Iter<'_, T> { self.inner.iter() }
}

// stub key: String-sized like the doc-test Pk; never constructed on the mr() lift path
type Pk = String;

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
pub enum Policy {
    Unsatisfiable,
    Trivial,
    Key(Pk),
    After(u32),
    Older(u32),
    Sha256([u8; 32]),
    Hash256([u8; 32]),
    Ripemd160([u8; 20]),
    Hash160([u8; 20]),
    Thresh(Threshold<Arc<Policy>, 0>),
}
// real crate: manual fmt::Debug for Policy<Pk> at semantic.rs L227
impl std::fmt::Debug for Policy {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result { f.write_str("Policy") }
}

impl Policy {
    // Verbatim from src/policy/semantic.rs L359-434 (Pk generic erased; Error arm kept).
    pub fn normalized(self) -> Policy {
        match self {
            Policy::Thresh(thresh) => {
                let mut ret_subs = Vec::with_capacity(thresh.n());

                let subs: Vec<_> = thresh
                    .iter()
                    .map(|sub| Arc::new(sub.as_ref().clone().normalized()))
                    .collect();
                let trivial_count = subs
                    .iter()
                    .filter(|&pol| *pol.as_ref() == Policy::Trivial)
                    .count();
                let unsatisfied_count = subs
                    .iter()
                    .filter(|&pol| *pol.as_ref() == Policy::Unsatisfiable)
                    .count();

                let n = subs.len() - unsatisfied_count - trivial_count; // remove all true/false
                let m = thresh.k().saturating_sub(trivial_count); // satisfy all trivial

                let is_and = m == n;
                let is_or = m == 1;

                for sub in subs {
                    match sub.as_ref() {
                        Policy::Trivial | Policy::Unsatisfiable => {}
                        Policy::Thresh(ref subthresh) => {
                            match (is_and, is_or) {
                                (true, true) => {
                                    ret_subs.push(Arc::new(Policy::Thresh(subthresh.clone())));
                                }
                                (true, false) if subthresh.k() == subthresh.n() => {
                                    ret_subs.extend(subthresh.iter().cloned())
                                }
                                (false, true) if subthresh.k() == 1 => {
                                    ret_subs.extend(subthresh.iter().cloned())
                                }
                                _ => ret_subs.push(Arc::new(Policy::Thresh(subthresh.clone()))),
                            }
                        }
                        x => ret_subs.push(Arc::new(x.clone())),
                    }
                }
                if m == 0 {
                    Policy::Trivial
                } else if m > ret_subs.len() {
                    Policy::Unsatisfiable
                } else if ret_subs.len() == 1 {
                    let policy = ret_subs.pop().unwrap();
                    Arc::try_unwrap(policy).unwrap()
                } else if is_and {
                    Policy::Thresh(Threshold::new(ret_subs.len(), ret_subs).unwrap())
                } else if is_or {
                    Policy::Thresh(Threshold::new(1, ret_subs).unwrap())
                } else {
                    Policy::Thresh(Threshold::new(m, ret_subs).unwrap())
                }
            }
            x => x,
        }
    }
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct MrLeaf {
    keys: Vec<u64>,
    k: usize,
}
impl MrLeaf {
    pub fn keys(&self) -> &Vec<u64> { &self.keys }
    pub fn k(&self) -> usize { self.k }
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum MrTree {
    Leaf(Arc<MrLeaf>),
    Branch(Arc<MrTree>, Arc<MrTree>),
}

impl MrTree {
    pub fn leaf(leaf: MrLeaf) -> Self { MrTree::Leaf(Arc::new(leaf)) }
    pub fn combine(left: MrTree, right: MrTree) -> Self {
        MrTree::Branch(Arc::new(left), Arc::new(right))
    }
    // Verbatim from src/descriptor/mr.rs L782-786.
    pub fn height(&self) -> usize {
        match self {
            MrTree::Leaf(..) => 0,
            MrTree::Branch(left, right) => 1 + core::cmp::max(left.height(), right.height()),
        }
    }
}

// Verbatim from src/descriptor/mr.rs L1121-1139 (impl Liftable<Pk> for Mr<Pk>), Error = String.
fn mr_lift(tree: &MrTree) -> Result<Policy, Error> {
    fn lift_tree(tree: &MrTree) -> Result<Policy, Error> {
        match tree {
            MrTree::Leaf(leaf) => {
                let keys = (0..leaf.keys().len())
                    .map(|_| Arc::new(Policy::Trivial))
                    .collect();
                Threshold::new(leaf.k(), keys)
                    .map(Policy::Thresh)
                    .map_err(|e| Error::Unexpected(e.to_string()))
            }
            MrTree::Branch(left, right) => Ok(Policy::Thresh(Threshold::or(
                Arc::new(lift_tree(left)?),
                Arc::new(lift_tree(right)?),
            ))),
        }
    }
    Ok(lift_tree(tree)?.normalized())
}

#[derive(Debug)]
enum Error {
    Unexpected(String),
}
impl Error {
    fn to_string(&self) -> String {
        match self {
            Error::Unexpected(s) => s.clone(),
        }
    }
}

fn build_chain(height: usize) -> MrTree {
    let leaf = || MrLeaf { keys: vec![1, 2, 3], k: 2 };
    let mut t = MrTree::leaf(leaf());
    for _ in 0..height {
        t = MrTree::combine(t, MrTree::leaf(leaf()));
    }
    t
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mode = args[1].clone();
    let height: usize = args[2].parse().unwrap();
    let stack: usize = args[3].parse().unwrap();

    let tree = build_chain(height);
    let h = thread::Builder::new()
        .stack_size(stack)
        .spawn(move || match mode.as_str() {
            "height" => {
                let hh = tree.height();
                assert_eq!(hh, height);
                println!("OK height walk, tree height {}", hh);
            }
            "lift" => {
                let pol = mr_lift(&tree).unwrap();
                // drop of the returned policy happens here, in this thread frame
                drop(pol);
                println!("OK lift+normalized+drop at height {}", height);
            }
            _ => panic!("bad mode"),
        })
        .unwrap();
    h.join().unwrap();
}
