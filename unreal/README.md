# HarbourStudy — 潮见港 UE 5.7 灯光与相机研究

这是「潮见港」街区的一套 Unreal Engine 5.7 本地灯光、材质和固定机位研究，不是网站主版本，也不是可直接上线的网页构建。产品入口、可步行的 Unity 版本和五家店交互仍以主仓库 `Xihe-51/AIGCNovel` 为准。

## 本分支包含

- `HarbourStudy.uproject`
- `Scripts/`：网格、贴图、材质、地图、大气、纯水的导入脚本，以及固定机位、巡游镜头和对比图工具
- `Config/`：UE 5.7 项目配置
- `Start-HarbourStudy.ps1`、`Build-HarbourStudy.ps1` 和仓库根目录的 `启动UE5商街.cmd`

本分支不包含生成目录：`Content/Harbour`、`Stage`、`Builds`、`Saved` 都被项目内 `.gitignore` 忽略。之前在本机生成的完整项目约 13.8 GB，其中大部分是重建产物和截图。

## 重建

需要：

- Unreal Engine 5.7（见 `.uproject` 的 `EngineAssociation`）
- Windows、Visual Studio 的 C++ 工具链，以及 UE 自带的 Python
- 用于 `stage.py` 的 Python 和主仓库本地的 Blender/Unity 世界资产（`art/district`、`front/src/world/local`）；这些资产不在本分支中
- 默认特效源路径是 `D:\wuwa_extract\out\honami_effects`，可通过 `-Effects` 调整

在仓库根目录运行：

```powershell
./unreal/Build-HarbourStudy.ps1 -Mode All
./unreal/Start-HarbourStudy.ps1
```

`Build-HarbourStudy.ps1` 默认从 `../front/src/world/local` 读取世界资产，可以用 `-Source` 指定其他位置。生成的 `Content`、`Stage` 和 `Builds` 留在本机，不进入分支。

## 范围

这套工程用于固定机位、灯光、材质、镜头和打包性能研究，包含：

- 11 张固定机位地图（入口、黄昏、瀑布、星轮、花园等）
- 本地动态灯、Lumen 全局光照和反射、TAA
- 瀑布、海面、天空、花瓣和摩天轮序列

它不包含玩家角色、可进入的五家店、室内、游戏 HUD 或网页交互。高画质档依赖 Lumen 和桌面延迟渲染；UE 5.9 的网页目标目前只提供实验性的移动渲染档，不能视为本工程的网页版。
