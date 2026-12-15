// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright 2026 Jeff DaSilva

fn main() {
    match std::env::args().nth(1).as_deref() {
        Some("--print-includedir") => println!(
            "{}",
            option_env!("RMAKE_INCLUDEDIR").unwrap_or("/usr/local/include")
        ),
        Some("--print-profile") => println!(
            "debug_assertions={} libdir={}",
            cfg!(debug_assertions),
            option_env!("RMAKE_LIBDIR").unwrap_or("/usr/local/lib")
        ),
        _ => println!("developer-flow-owned-executable"),
    }
}
