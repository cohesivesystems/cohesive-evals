//! Transport mappings only. Return the committed decision's snapshot, so
//! another command cannot change what this response reports.
use super::{Code, Host, Json, failed, point, reply};
use axum::{
    Router,
    body::Bytes,
    extract::{Path, State},
    http::{HeaderMap, header::CONTENT_TYPE},
    response::{IntoResponse, Response},
    routing::{get, post},
};
use serde::Deserialize;
use serde_json::json;

enum View {
    Summary,
    Shipping,
}

async fn apply(host: Host, id: String, method: &str, input: Json, view: View) -> Response {
    let decision = match host.pg.command(method, &id, input).await {
        Ok(Some(value)) => value,
        Ok(None) => return Code::NOT_FOUND.into_response(),
        Err(reason) => return failed(reason),
    };
    if decision["applied"] != true {
        return reply(Code::CONFLICT, json!({"code":decision["outcome"]}));
    }
    let order = &decision["after"];
    let mut body = json!({"id": order["id"], "status": order["status"]});
    if matches!(view, View::Shipping) {
        body["held"] = order["held"].clone();
        body["remaining"] = order["remaining"].clone();
    }
    reply(Code::OK, body)
}

#[derive(Deserialize)]
struct Shipment {
    quantity: i32,
}

async fn ship(
    State(host): State<Host>,
    Path(id): Path<String>,
    headers: HeaderMap,
    body: Bytes,
) -> Response {
    let media = headers
        .get(CONTENT_TYPE)
        .and_then(|h| h.to_str().ok())
        .and_then(|h| h.split(';').next())
        .unwrap_or_default()
        .trim();
    if !media.eq_ignore_ascii_case("application/json")
        && !media.to_ascii_lowercase().ends_with("+json")
    {
        return Code::UNSUPPORTED_MEDIA_TYPE.into_response();
    }
    let Ok(input) = serde_json::from_slice::<Shipment>(&body) else {
        return Code::BAD_REQUEST.into_response();
    };
    apply(
        host,
        id,
        "ship",
        json!({"quantity":input.quantity}),
        View::Shipping,
    )
    .await
}

pub(super) fn routes() -> Router<Host> {
    let mut router = Router::new()
        .route(
            "/orders/{id}/shipping",
            get(|State(h), Path(id)| point(h, "shipping", id)),
        )
        .route("/orders/{id}/ship", post(ship));
    for method in ["submit", "cancel", "pack", "unpack"] {
        router = router.route(
            &format!("/orders/{{id}}/{method}"),
            post(move |State(h), Path(id)| apply(h, id, method, json!({}), View::Summary)),
        );
    }
    for (path, held) in [("hold", true), ("release", false)] {
        router = router.route(
            &format!("/orders/{{id}}/{path}"),
            post(move |State(h), Path(id)| {
                apply(h, id, "changeHold", json!({"held":held}), View::Shipping)
            }),
        );
    }
    router
}
