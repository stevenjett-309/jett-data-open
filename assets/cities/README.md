# 城市建筑线稿

本目录存放 JETT DATA 自绘的离线 SVG。城市选项、地标名称和稳定 ID 由 `catalog.json` 管理。首批按 2025 完整年度中国内地城市 GDP 总量选十城。

`charts.city` 默认为空字符串。启用后，线稿会显示在数据图表顶部，避开标题、文字及队标。线稿跨越页眉边线时，局部衬底延续纸面颜色。统计、内容坐标及集锦封面保持原样。已生成的历史图片保留原样，使用当前设置重新生成即可使用新图。

## 线稿规范

- 使用 `0 0 420 102` 的画布。地标以 `data-landmark` 标记，名称与目录一致。为适配横幅，按辨识度调整建筑的相对位置与比例。
- 外轮廓、结构线、幕墙与远景采用不同线宽和透明度。保留各层线宽，整体随画布缩放。阴影与描边共用 `currentColor`，让同一份图适应浅色、深色报告。
- 随软件分发，不引用外部字体、图片或脚本。修改后应同时检查设置预览、比赛战报、球队报告及球员卡。

## 地标识别参考

- [上海市文旅局：陆家嘴建筑群](https://whlyj.sh.gov.cn/jqxxgk/20210622/c6dd0b03b83b4588a9e652a60067e7b0.html)
- [上海中心](https://www.skyscrapercenter.com/building/shanghai-tower/56/)、[金茂大厦](https://www.skyscrapercenter.com/building/id/189)、[环球金融中心](https://www.skyscrapercenter.com/building/building/131)
- [北京市政府：城市标志性建筑](https://www.beijing.gov.cn/cs/gncs/zcwj/202603/P020260327597767453194.pdf)
- [深圳市政府：城市地标](https://www.sz.gov.cn/cn/xxgk/zfxxgj/bmdt/content/post_12180778.html)
- [华润总部大厦](https://www.skyscrapercenter.com/building/china-resources-headquarters/14589)
- [重庆市政府：山城滨江地标](https://admin.cq.gov.cn/zwgk/zfxxgkml/zdlyxxgk/ggwh/ly/zxdt/202604/t20260429_15643142.html)
- [广州市海珠区政府：广州塔](https://www.haizhu.gov.cn/hzdt/ztlm/tzhz/rjhj/lyjd/csmp/content/post_9190964.html)
- [广州国际金融中心](https://www.skyscrapercenter.com/building/wd/174)、[广州周大福金融中心](https://www.skyscrapercenter.com/guangzhou/the-ctf-guangzhou/176)
- [苏州市政府：苏州建筑地标](https://www.suzhou.gov.cn/gzdmksz/hdjs/202312/52f0a745f9694a8aa053474b5eba1baa.shtml)
- [成都全搜索：一环双塔与安顺廊桥](https://topvote.chengdu.cn/acts/2021_lzxsd/index.php)
- [武汉市政府：一桥两山](https://www.wuhan.gov.cn/zjwh/whly/202602/t20260215_2730613.shtml)
- [2025 年经济十强城市范围](https://www.nbd.com.cn/articles/2026-02-06/4251742.html)
