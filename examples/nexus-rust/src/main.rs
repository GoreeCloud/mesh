// SPDX-License-Identifier: Apache-2.0
//! Independent synthetic read fixture. Not for production or real credentials.
use http_body_util::Full;
use hyper::body::{Bytes, Incoming};
use hyper::header::{self, HeaderMap};
use hyper::server::conn::http1;
use hyper::service::service_fn;
use hyper::{Method, Request, Response, StatusCode};
use hyper_util::rt::TokioIo;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    convert::Infallible,
    io::{self, Read, Write},
    sync::Arc,
    time::Duration,
};
use subtle::ConstantTimeEq;
use tokio::{net::TcpListener, sync::Semaphore};

const LEGACY: [&str; 2] = [
    "mesh__fixture_alpha_status__status_read",
    "mesh__fixture_beta_status__status_read",
];
const PORTABLE: [&str; 2] = ["fixture.alpha.status.read", "fixture.beta.status.read"];
const INPUT: &str = include_str!("../contracts/read-input.schema.json");
const OUTPUT: &str = include_str!("../contracts/read-output.schema.json");
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Config {
    alpha_token: String,
    beta_token: String,
}
struct State {
    host: String,
    tokens: [String; 2],
    input: Value,
    output: Value,
}

fn valid_token(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
fn single<'a>(h: &'a HeaderMap, name: &str) -> Option<&'a str> {
    let mut values = h.get_all(name).iter();
    let value = values.next()?.to_str().ok()?;
    if values.next().is_some() {
        None
    } else {
        Some(value)
    }
}
fn valid_id(s: &str) -> bool {
    s.len() <= 100
        && s.split('.').count() >= 3
        && s.split('.').all(|part| {
            let mut bytes = part.bytes();
            bytes.next().is_some_and(|b| b.is_ascii_lowercase())
                && bytes.all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
                && !part.ends_with('-')
        })
}
fn status_data() -> Value {
    json!({"environment":"synthetic-local-only","evidence_status":"prototype",
        "state":"ok","observed_at":"2026-10-26T00:00:00.000Z"})
}
fn payload(state: &State, version: &str, scope: usize, id: Option<&str>) -> Option<Value> {
    let permitted = if version == "0.1" {
        LEGACY[scope]
    } else {
        PORTABLE[scope]
    };
    match id {
        Some(id) if id == permitted => {
            Some(json!({"ok":true,"version":version,"data":status_data()}))
        }
        Some(_) => None,
        None => {
            let mut descriptor =
                json!({"id":permitted,"operation":"read","environment":"synthetic-local-only"});
            if version == "0.2" {
                descriptor["input_schema"] = state.input.clone();
                descriptor["output_schema"] = state.output.clone();
                descriptor["effect"] = json!("read-only");
            }
            Some(json!({"ok":true,"version":version,"capabilities":[descriptor]}))
        }
    }
}
fn response(method: &Method, status: StatusCode, value: Value) -> Response<Full<Bytes>> {
    let body = serde_json::to_vec(&value).expect("inert fixture JSON");
    let len = body.len();
    let mut builder = Response::builder()
        .status(status)
        .header(
            header::CONTENT_TYPE,
            if status.is_success() {
                "application/json"
            } else {
                "application/problem+json"
            },
        )
        .header(header::CACHE_CONTROL, "no-store")
        .header(header::CONTENT_LENGTH, len)
        .header(header::CONNECTION, "close")
        .header("x-content-type-options", "nosniff");
    if status == StatusCode::UNAUTHORIZED {
        builder = builder.header(header::WWW_AUTHENTICATE, "Bearer");
    }
    if status == StatusCode::METHOD_NOT_ALLOWED {
        builder = builder.header(header::ALLOW, "GET, HEAD");
    }
    builder
        .body(Full::new(if *method == Method::HEAD {
            Bytes::new()
        } else {
            Bytes::from(body)
        }))
        .expect("static headers")
}
fn problem(method: &Method, status: StatusCode) -> Response<Full<Bytes>> {
    response(
        method,
        status,
        json!({"type":"about:blank","status":status.as_u16(),"title":status.canonical_reason().unwrap_or("Error")}),
    )
}
fn route(req: Request<Incoming>, state: &State) -> Response<Full<Bytes>> {
    let method = req.method();
    let h = req.headers();
    if single(h, "host") != Some(state.host.as_str())
        || [
            "origin",
            "forwarded",
            "x-forwarded-for",
            "x-forwarded-host",
            "x-forwarded-proto",
            "transfer-encoding",
            "expect",
            "upgrade",
        ]
        .iter()
        .any(|key| h.contains_key(*key))
        || (h.contains_key("content-length") && single(h, "content-length") != Some("0"))
        || req.uri().scheme().is_some()
        || req.uri().authority().is_some()
    {
        return problem(method, StatusCode::BAD_REQUEST);
    }
    let Some(token) = single(h, "authorization")
        .and_then(|v| v.strip_prefix("Bearer "))
        .filter(|v| valid_token(v))
    else {
        return problem(method, StatusCode::UNAUTHORIZED);
    };
    let a = token.as_bytes().ct_eq(state.tokens[0].as_bytes());
    let b = token.as_bytes().ct_eq(state.tokens[1].as_bytes());
    if !(bool::from(a | b)) {
        return problem(method, StatusCode::UNAUTHORIZED);
    }
    let scope = if bool::from(a) { 0 } else { 1 };
    if req.uri().query().is_some() {
        return problem(method, StatusCode::NOT_FOUND);
    }
    let path = req.uri().path();
    let matched = ["0.1", "0.2"].iter().find_map(|v| {
        let base = format!("/nexus/{v}/capabilities");
        if path == base {
            Some((*v, None))
        } else {
            path.strip_prefix(&format!("{base}/"))
                .filter(|s| {
                    if *v == "0.2" {
                        valid_id(s)
                    } else {
                        s.len() >= 2
                            && s.len() <= 101
                            && s.as_bytes()[0].is_ascii_lowercase()
                            && s.bytes()
                                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_')
                    }
                })
                .map(|s| (*v, Some(s)))
        }
    });
    let Some((version, id)) = matched else {
        return problem(method, StatusCode::NOT_FOUND);
    };
    if *method != Method::GET && *method != Method::HEAD {
        return problem(method, StatusCode::METHOD_NOT_ALLOWED);
    }
    match payload(state, version, scope, id) {
        Some(value) => response(method, StatusCode::OK, value),
        None => problem(method, StatusCode::NOT_FOUND),
    }
}
async fn serve(config: Config) -> Result<(), Box<dyn std::error::Error>> {
    if !valid_token(&config.alpha_token)
        || !valid_token(&config.beta_token)
        || bool::from(
            config
                .alpha_token
                .as_bytes()
                .ct_eq(config.beta_token.as_bytes()),
        )
    {
        return Err("distinct ephemeral fixture tokens required".into());
    }
    let listener = TcpListener::bind(("127.0.0.1", 0)).await?;
    let host = listener.local_addr()?.to_string();
    let state = Arc::new(State {
        host: host.clone(),
        tokens: [config.alpha_token, config.beta_token],
        input: serde_json::from_str(INPUT)?,
        output: serde_json::from_str(OUTPUT)?,
    });
    println!("http://{host}");
    io::stdout().flush()?;
    let slots = Arc::new(Semaphore::new(16));
    // Hard fixture lifetime; no background service or externally configured address.
    let _ = tokio::time::timeout(Duration::from_secs(30), async {
        loop {
            let Ok((stream, _)) = listener.accept().await else {
                break;
            };
            let Ok(slot) = slots.clone().try_acquire_owned() else {
                drop(stream);
                continue;
            };
            let state = state.clone();
            tokio::spawn(async move {
                let _slot = slot;
                let service = service_fn(move |req| {
                    let state = state.clone();
                    async move { Ok::<_, Infallible>(route(req, &state)) }
                });
                let mut builder = http1::Builder::new();
                builder.keep_alive(false).max_headers(32).max_buf_size(8192);
                let _ = tokio::time::timeout(
                    Duration::from_secs(3),
                    builder.serve_connection(TokioIo::new(stream), service),
                )
                .await;
            });
        }
    })
    .await;
    Ok(())
}
#[tokio::main(flavor = "current_thread")]
async fn main() {
    let mut raw = Vec::new();
    let result = (|| -> Result<Config, Box<dyn std::error::Error>> {
        io::stdin().take(1025).read_to_end(&mut raw)?;
        if raw.len() > 1024 {
            return Err("fixture config too large".into());
        }
        Ok(serde_json::from_slice(&raw)?)
    })();
    let success = match result {
        Ok(config) => serve(config).await.is_ok(),
        Err(_) => false,
    };
    if success {
        return;
    }
    eprintln!("fixture initialization failed");
    std::process::exit(1);
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn portable_grammar() {
        for id in PORTABLE {
            assert!(valid_id(id));
        }
        for id in [
            "a.b", "a..b.c", "a.B.c", "a.b.c-", "a.b.1", "a.b.%63", "a.b.c_d",
        ] {
            assert!(!valid_id(id));
        }
    }
    #[test]
    fn scope_and_contract() {
        let s = State {
            host: String::new(),
            tokens: [String::new(), String::new()],
            input: serde_json::from_str(INPUT).unwrap(),
            output: serde_json::from_str(OUTPUT).unwrap(),
        };
        for v in ["0.1", "0.2"] {
            for n in 0..2 {
                let ids = if v == "0.1" { LEGACY } else { PORTABLE };
                assert!(payload(&s, v, n, Some(ids[1 - n])).is_none());
                assert!(payload(&s, v, n, Some(ids[n])).is_some());
                let d = payload(&s, v, n, None).unwrap();
                assert_eq!(d["capabilities"][0]["id"], ids[n]);
                if v == "0.2" {
                    assert_eq!(d["capabilities"][0]["output_schema"], s.output);
                }
            }
        }
    }
    #[test]
    fn strict_config() {
        assert!(serde_json::from_str::<Config>(
            r#"{"alpha_token":"a","alpha_token":"b","beta_token":"c"}"#
        )
        .is_err());
        assert!(serde_json::from_str::<Config>(
            r#"{"alpha_token":"a","beta_token":"b","host":"0.0.0.0"}"#
        )
        .is_err());
        assert!(!valid_token(&"A".repeat(64)));
    }
}
