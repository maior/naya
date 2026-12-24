//! The same calculation in Rust written by hand, called from Python through PyO3.
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

const MOVES: [i64; 5] = [-50, -25, 0, 25, 50];

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct Loan {
    principal: i64,
    rate: i64,
    months: i64,
}

#[derive(IntoPyObject)]
struct Month {
    month: i64,
    payment: i64,
    interest: i64,
    left: i64,
}

#[derive(IntoPyObject)]
struct Stress {
    average: i64,
    worst: i64,
    over: i64,
}

impl Loan {
    /// Refuses a loan outside of the limits and says which it is.
    fn check(&self) -> Result<(), &'static str> {
        if !(1..=1_000_000_000_000).contains(&self.principal) {
            return Err("the principal must be from 1 to 1000000000000");
        }
        if !(0..=2000).contains(&self.rate) {
            return Err("the rate must be from 0 to 2000");
        }
        if !(1..=480).contains(&self.months) {
            return Err("the months must be from 1 to 480");
        }
        Ok(())
    }
}

/// What is paid each month so that nothing is left after these months.
fn payment(left: i64, rate: i64, months: i64) -> i64 {
    if rate == 0 {
        return (left + months - 1) / months;
    }
    let r = rate as f64 / 120_000.0;
    (left as f64 * r / (1.0 - (1.0 + r).powf(-(months as f64)))).round() as i64
}

/// Of one month, rounded to the won.
fn interest(left: i64, rate: i64) -> i64 {
    (left * rate + 60_000) / 120_000
}

#[pyfunction]
fn schedule(loan: Loan) -> PyResult<Vec<Month>> {
    loan.check().map_err(PyValueError::new_err)?;
    let pay = payment(loan.principal, loan.rate, loan.months);
    let mut left = loan.principal;
    let months = (1..=loan.months)
        .map(|month| {
            let cost = interest(left, loan.rate);
            let back = if month == loan.months {
                left
            } else {
                left.min(pay - cost)
            };
            left -= back;
            Month {
                month,
                payment: back + cost,
                interest: cost,
                left,
            }
        })
        .collect();
    Ok(months)
}

/// Every year the rate moves by chance. How much interest is paid, and how often does a payment go over the limit?
#[pyfunction]
fn stress(loan: Loan, limit: i64, scenarios: i64, seed: i64) -> PyResult<Stress> {
    loan.check().map_err(PyValueError::new_err)?;
    if !(1..=1_000_000).contains(&scenarios) {
        return Err(PyValueError::new_err(
            "the scenarios must be from 1 to 1000000",
        ));
    }
    if seed < 0 {
        return Err(PyValueError::new_err("the seed must not be negative"));
    }
    let mut chance = seed % 2_147_483_646 + 1;
    let (mut total, mut worst, mut over) = (0, 0, 0);
    for _ in 0..scenarios {
        let (mut left, mut rate) = (loan.principal, loan.rate);
        let mut pay = payment(left, rate, loan.months);
        let mut highest = pay;
        let mut paid = 0;
        for m in 0..loan.months {
            if m > 0 && m % 12 == 0 {
                chance = chance * 48_271 % 2_147_483_647;
                rate = (rate + MOVES[(chance % 5) as usize]).clamp(0, 2000);
                pay = payment(left, rate, loan.months - m);
                highest = highest.max(pay);
            }
            let cost = interest(left, rate);
            left -= left.min(pay - cost);
            paid += cost;
        }
        total += paid;
        worst = worst.max(paid);
        over += i64::from(highest > limit);
    }
    Ok(Stress {
        average: total / scenarios,
        worst,
        over,
    })
}

#[pymodule]
fn loan_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(schedule, m)?)?;
    m.add_function(wrap_pyfunction!(stress, m)?)
}
