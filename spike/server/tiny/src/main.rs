#[path="../../logic.rs"] mod logic;
use std::io::Read;
fn main(){ let p=logic::start(); let s=tiny_http::Server::http(("127.0.0.1",p)).unwrap();
 std::thread::scope(|sc|{ for _ in 0..32 { sc.spawn(||loop{ let mut r=s.recv().unwrap(); let mut b=String::new(); let _=r.as_reader().take(65536).read_to_string(&mut b);
  let (c,t)=logic::route(&r.method().to_string(),r.url(),&b); let _=r.respond(tiny_http::Response::from_string(t).with_status_code(c)); }); } }); }
