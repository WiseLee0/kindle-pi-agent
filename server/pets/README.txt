把宠物图片放进这个目录,渲染器会自动使用(不放则用内置矢量猫兜底)。

【生成方式 · 推荐】
  本机启动 hilo hub 网关后,一键生成全套表情:
      python3 gen_pets.py base   # 先生成基准形象,确认长相
      python3 gen_pets.py all    # 以基准形象为参考生成全部表情
  原始图备份在 _raw/,重跑某个表情: python3 gen_pets.py busy night

【命名方式 · 按心情/情景】
  happy.png      开心    有任务完成
  celebrate.png  庆祝    今日完成 >= 3 个
  focused.png    专注    有任务进行中
  busy.png       忙碌    进行中 >= 3 个
  worried.png    担心    有任务失败
  sleepy.png     犯困    空闲
  night.png      深夜    空闲且 23点~5点
  morning.png    早晨    空闲且 5点~9点
  pet.png        兜底    以上都缺时通用

  缺图回退: celebrate→happy busy→focused night→sleepy morning→happy → pet.png

【图片要求】
  · PNG 格式,强烈建议带透明背景(gen_pets.py 已自动抠好)
  · 建议 800px 以上见方,程序会自动等比缩放居中
  · 彩色图会自动转成墨水屏灰度;线条清晰、对比强烈的图效果最好
  · 若用照片、想要更细腻的层次: PET_DITHER=1 python3 server.py

改完无需重启服务,Kindle 下次刷新时自动生效。
