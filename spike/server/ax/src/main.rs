#[path="../../logic.rs"] mod logic;
use axum::{Router,http::{Method,Uri,StatusCode},extract::DefaultBodyLimit};
async fn all(m:Method,u:Uri,b:String)->(StatusCode,String){ let (c,t)=tokio::task::spawn_blocking(move||logic::route(m.as_str(),u.path(),&b)).await.unwrap_or((500,"{}".into())); (StatusCode::from_u16(c).unwrap(),t) }
fn main(){ let p=logic::start(); tokio::runtime::Builder::new_multi_thread().enable_all().max_blocking_threads(32).build().unwrap().block_on(async{
 let l=tokio::net::TcpListener::bind(("127.0.0.1",p)).await.unwrap(); axum::serve(l,Router::new().fallback(all).layer(DefaultBodyLimit::max(65536))).with_graceful_shutdown(async{let _=tokio::signal::ctrl_c().await;}).await.unwrap(); }) }
