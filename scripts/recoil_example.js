# 压枪示例：连点 + 逐发下压补偿
# 用法：在「脚本」页打开本文件，点运行；或绑定到某个键（动作选「运行脚本函数」）
#      函数名就是绑定里填的参数，例如 spray10

fn spray10() {
  let pull = 3          # 每发下压像素
  repeat 10 {
    click
    sleepRand 88 108    # 射速抖动，接近人手
    move 0 pull
    pull = pull + 1     # 后坐力逐渐变大
  }
  # 收尾把枪口拉回，避免持续压到地上
  move 0 -20
}

fn tapFire(n) {
  repeat n {
    click
    sleepRand 40 70
  }
}

fn reloadSafe() {
  release               # 先松开所有键
  key r
  sleep 900
}
