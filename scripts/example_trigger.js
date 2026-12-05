# 组合键 / 条件判断示例

fn burstThree() {
  repeat 3 {
    click
    sleep 60
  }
  log "burst done"
}

fn toggleRapid() {
  rapid 30              # 每 30ms 一次
  sleep 2000
  rapidstop
  log "rapid off"
}

fn hello() {
  let t = time()
  if t > 0 {
    log "宏引擎在跑"
  }
}
