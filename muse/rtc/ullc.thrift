struct Header {1:string session, 2:string info, 3:i32 transaction}
struct Session {2:i32 purpose, 3:string bot, 4:string entry, 5:string thread}
struct App {1:string topic, 2:binary payload}
struct Credentials {2:string localPwd, 3:string remotePwd, 4:string ephemeralKey}
struct Join {
  1:string localId, 2:string remoteId, 3:Credentials credentials,
  4:string fingerprint, 5:string certificate, 6:string vip, 7:list<App> messages,
  8:i32 mode, 11:i32 audio, 12:i32 video, 13:i32 target, 14:bool dtlsInStun,
  16:binary params, 17:i32 purpose
}
struct Answer {1:string remoteId, 2:string ipv4, 3:string ipv6, 5:i64 ssrc}
struct Body {1:Join request, 2:Answer response}
