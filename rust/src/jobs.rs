//! Long operations that report progress to Python.
//!
//! Python starts a job and then asks for one step at a time. Each question waits for
//! the next report or the result, so that Rust never calls back into Python.
use crate::trace;
use serde::Serialize;
use serde_json::Value;
use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{mpsc, Arc, LazyLock, Mutex, PoisonError};

/// One answer of a job.
#[derive(Serialize, Debug, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Step {
    /// Progress; more steps follow.
    Event(Value),
    /// The last step.
    Result(Value),
}

/// What a job sends: progress or its outcome.
type Report = Result<Step, String>;
/// Receiving ends of the running jobs.
type Jobs = HashMap<u64, Arc<Mutex<mpsc::Receiver<Report>>>>;

static JOBS: LazyLock<Mutex<Jobs>> = LazyLock::new(Mutex::default);
static LAST: AtomicU64 = AtomicU64::new(0);

/// Sends progress; it stays quiet when nobody listens any more.
pub struct Progress(mpsc::Sender<Report>);

impl Progress {
    /// Report progress.
    ///
    /// Parameters: self - reporter; event - what to show.
    /// Returns: nothing.
    pub fn send(&self, event: impl Serialize) {
        trace!("Progress::send: event={}", std::any::type_name_of_val(&event));
        if let Ok(event) = serde_json::to_value(event) {
            let _ = self.0.send(Ok(Step::Event(event)));
        }
        trace!("Progress::send: result=()");
    }
}

/// Start work on its own thread.
///
/// Parameters: work - operation that reports progress and returns its result.
/// Returns: the number of the job.
pub fn start(work: impl FnOnce(&Progress) -> Result<Value, String> + Send + 'static) -> u64 {
    trace!("jobs::start: work=function");
    let (sender, receiver) = mpsc::channel();
    let job = LAST.fetch_add(1, Ordering::Relaxed) + 1;
    JOBS.lock().unwrap_or_else(PoisonError::into_inner).insert(job, Arc::new(Mutex::new(receiver)));
    std::thread::spawn(move || {
        let progress = Progress(sender);
        let outcome = work(&progress).map(Step::Result);
        let _ = progress.0.send(outcome);
    });
    trace!("jobs::start: result={job}");
    job
}

/// Wait for the next step of a job.
///
/// Parameters: job - number from `start`.
/// Returns: the step, or why the job failed. The job is forgotten after its last step.
pub fn next(job: u64) -> Result<Step, String> {
    trace!("jobs::next: job={job}");
    let receiver = JOBS.lock().unwrap_or_else(PoisonError::into_inner).get(&job).cloned();
    let receiver = receiver.ok_or_else(|| format!("unknown job {job}"))?;
    let step = receiver.lock().unwrap_or_else(PoisonError::into_inner).recv();
    let result = step.unwrap_or_else(|_| Err("the job ended unexpectedly".into()));
    if !matches!(result, Ok(Step::Event(_))) {
        JOBS.lock().unwrap_or_else(PoisonError::into_inner).remove(&job);
    }
    trace!("jobs::next: result={}", result.is_ok());
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// Deliver progress in order, then the result, then nothing.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn delivers_steps_in_order() {
        trace!("delivers_steps_in_order: parameters=none");
        let job = start(|progress| {
            progress.send(1);
            progress.send(2);
            Ok(json!("done"))
        });
        assert_eq!(next(job), Ok(Step::Event(json!(1))));
        assert_eq!(serde_json::to_value(next(job).unwrap()).unwrap(), json!({"event": 2}));
        assert_eq!(next(job), Ok(Step::Result(json!("done"))));
        assert!(next(job).is_err());
        let failing = start(|_| Err("no".into()));
        assert_eq!(next(failing), Err("no".into()));
        let crashing = start(|_| panic!("expected by the test"));
        assert!(next(crashing).unwrap_err().contains("unexpectedly"));
        trace!("delivers_steps_in_order: result=()");
    }
}
