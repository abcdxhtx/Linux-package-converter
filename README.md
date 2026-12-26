# 软件包转换器

模块化的软件包格式转换工具。软件本体只负责界面、设置和与转换器的通信，本身不包含任何转换逻辑；每个转换器都是一个独立目录中的配置文件和 Python 模块。

当前版本：**V0.5 测试版**。版本、开发者和许可证等信息集中保存在 [`app/info/info.json`](app/info/info.json)。

## 运行

需要 Python 3.14 和 PySide6 6.12.1；Python 3.14 以下的版本还需要 `zstandard` 来处理 zstd 压缩。

```bash
./run.sh          # 自动创建虚拟环境、安装依赖并启动
```

`run.sh` 安装依赖时默认使用清华 PyPI 镜像；如果需要换源，可以设置 `PIP_INDEX_URL`，例如：

```bash
PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple ./run.sh
```

也可以手动运行：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

`run.sh` 不强制指定 Qt 平台，Wayland 会话下会直接以原生 Wayland 启动。它还会尝试加载系统中的 fcitx5 Qt 插件、设置输入法环境变量和启动 fcitx5。需要中文输入时，请确保系统已安装 `fcitx5` 和 `fcitx5-qt`。如果确实需要回退到 XWayland，可以手动指定：


## 界面

- **主界面**：显示已经接入引擎的转换器卡片，可按名称搜索，支持 `Ctrl+F` 聚焦搜索框。
- **设置页**：左侧分类导航，右侧显示当前分类内容。包含外观（主题、QSS、控件大小、转换器顺序）、转换器声明的设置分类、转换器和目录管理。每个分类使用独立滚动区，切换分类时会回到顶部；内容较少时不会出现多余的滚动空间。
- **转换页**：主窗口内的页面，不是独立弹窗。包含源文件、输出、读取信息、软件包信息、依赖映射表、进度条、日志、输出目录、压缩等级和开始转换等控件。
- **自定义标题栏**：无边框窗口，支持拖动、最大化、还原和关闭；设置按钮进入设置页，进入子页面后变为返回按钮。

## 目录结构

```text
软件包转换器/
├── main.py                    # 程序入口
├── run.sh                     # 一键启动脚本
├── requirements.txt
├── app/                       # 与窗口无关的基础设施
│   ├── metadata.py            # 读取软件自身的信息
│   ├── info/info.json         # 软件版本、开发者、许可证等信息
│   ├── theme.py               # 主题和控件大小生成 QSS
│   ├── appearance.py          # 外观设置读写与应用
│   ├── commands.py            # 命令解析模块（当前界面未接出）
│   ├── settings_store.py      # 单文件 JSON 设置读写
│   └── ui_loader.py           # 运行时加载 .ui 文件
├── ui/                        # Qt Designer 静态界面
│   ├── main_window.ui
│   ├── settings_page.ui
│   └── convert_page.ui
├── windows/                   # 界面响应与交互逻辑
│   ├── main_window.py
│   ├── settings_page.py
│   ├── settings_widgets.py
│   ├── convert_page.py        # 转换页、后台读取/转换线程
│   ├── file_chooser.py        # 自定义文件/文件夹选择框
│   ├── log_window.py          # 转换日志窗口
│   ├── message_dialog.py      # 自定义消息弹窗
│   ├── version_dialog.py      # 关于/版本信息弹窗
│   └── widgets.py             # 转换器卡片
├── converters/                # 转换器与转换引擎
│   ├── base.py                # PackageConverter 抽象接口
│   ├── controls.py            # 设置控件/转换页控件协议
│   ├── registry.py            # 转换器注册表和元信息
│   ├── loader.py              # 按 id 加载转换器实现
│   ├── inspect.py             # 包信息预览数据结构
│   ├── deb_archive.py         # .deb 解析与安全解包
│   ├── arch_package.py        # 生成 .PKGINFO/.MTREE/.pkg.tar.zst
│   ├── deps.py                # Debian → Arch 依赖映射
│   ├── data/deb_arch_deps.json# 内置依赖映射表
│   └── impl/
│       └── deb2arch/          # 一个转换器一个独立目录
│           ├── converter.py   # 转换器实现
│           ├── converter.json # 转换器元信息和格式声明
│           ├── __init__.py
│           ├── __main__.py    # 命令行入口
│           └── data/          # 运行时生成的插件设置
├── examples/                  # 自定义 QSS 示例
├── assets/                    # 应用图标和下拉箭头等界面资源
│   ├── icon.svg
│   └── chevron-down.svg
├── config/                    # 运行时生成的主程序设置
├── LICENSE
└── README.md
```

## DEB → Arch Linux 转换器

当前唯一接入的转换器是 `deb2arch`，入口有两个：

- **界面**：主界面点击「deb 转 Arch Linux」卡片，进入转换页，选择 `.deb` 或文件夹，读取包信息，选择输出位置并开始转换。
- **命令行**：

```bash
.venv/bin/python -m converters.impl.deb2arch 包.deb -o 输出目录
```

输出是 Arch Linux 的 `.pkg.tar.zst` 软件包，可用 `pacman -Qip` 查看元数据，用 `pacman -U` 安装。

转换页支持：

- 选择 `.deb` 文件或文件夹作为输入；文件夹输入会列出其中可转换的文件；
- 读取软件包信息：包名、版本、架构、安装后大小、开发者、邮箱、主页、许可证和依赖映射；
- 选择输出格式与位置，也始终可以选择「文件夹」输出；
- 转换页底部的临时压缩等级滑块（1～19），只影响本次转换；
- 后台线程执行转换，实时显示进度和日志；
- 转换完成后打开输出目录。

转换规则：

- 支持 `.deb` 的 `control.tar.{gz,xz,zst,bz2}` 和 `data.tar.{gz,xz,zst,bz2}`；
- 自动把 Debian 的 `/bin`、`/sbin`、`/lib`、`/lib64` 映射到 Arch 的 `/usr` 布局；
- 依赖按内置映射表尽力转换，未命中映射的依赖默认保留原名；也可以在设置页切换为跳过；
- 保留文件权限（包括 setuid）、符号链接和 conffiles；
- 生成 `.PKGINFO` 和 `.MTREE`，包内文件属主统一为 `root:root`；
- 暂不转换 Debian 维护脚本（`preinst`、`postinst`、`prerm`、`postrm`），日志会列出被跳过的脚本。

### 依赖映射表

内置映射表位于 `converters/data/deb_arch_deps.json`，是转换器运行所需的数据文件。设置页的「依赖处理」分类中有一个由转换器申请的「打开映射表文件」按钮，点击后会用系统默认程序打开这个文件。也可以在用户目录添加自定义映射：

```text
~/.config/softpkg-converter/deb_arch_deps.user.json
```

文件格式是「Debian 包名 → Arch 包名」的 JSON 对象，用户表中的同名条目优先于内置表。

### 未映射依赖策略

「依赖处理」和「输入法」分类都由 `deb2arch` 转换器在自己的 `provide_settings()` 中声明，软件本体不写死这些分类。其中「依赖处理」包含「未映射依赖」选项；「输入法」分类包含一个可选的「为 Electron 应用添加 Wayland 输入法参数」复选框。默认关闭，转换时保持原样；打开后会给 Electron 应用的桌面启动项追加 `--ozone-platform=wayland` 和 `--enable-wayland-ime`，用于解决 Wayland 下无法输入中文的问题。

- **保留原名（默认）**：按 Debian 原名写入，信息完整，但 pacman 可能提示无法解决依赖；
- **跳过**：未命中映射表的依赖不写入 Arch 包，只在日志中提示。

## 转换器插件

一个转换器由独立目录、配置文件 `converter.json` 和 Python 实现组成。软件本体只通过 `converters.registry` 和 `PackageConverter` 接口认识转换器，不依赖具体实现。

### 配置文件

示例：`converters/impl/deb2arch/converter.json`

```json
{
  "id": "deb2arch",
  "name": "deb 转 Arch Linux",
  "description": "将 Debian / Ubuntu 的 .deb 软件包转换为 Arch Linux 的 .pkg.tar.zst 包。",
  "module": "converters.impl.deb2arch",
  "implemented": true,
  "version": "1.0.0",
  "release_date": "2026-12-13",
  "developer": "github sxhtxa",
  "developer_email": "923900290@qq.com",
  "website": "",
  "license": "MIT",
  "category": "软件包格式转换",
  "source_formats": ["deb"],
  "target_formats": ["pkg.tar.zst"],
  "changelog": [
    "1.0.0（2026-12-13）：首个正式版本，支持 control/data 解析与依赖映射。"
  ]
}
```

把转换器加入 `converters/registry.py` 的 `_CONVERTERS`（或调用 `register()`）后，界面会自动列出，无需修改界面代码。

### PackageConverter 接口

实现 `converters.base.PackageConverter`：

| 方法 | 作用 |
| --- | --- |
| `source_formats()` | 返回可接受的源文件扩展名（不带点）。 |
| `output_formats(source=None)` | 返回可输出的格式，不包含软件强制提供的「文件夹」。`source=None` 表示尚未选择输入。 |
| `inspect(source)` | 可选；返回 `PackageInspection`，供转换页显示包信息。 |
| `convert(source, destination, progress=None, workdir=None, options=None)` | 执行转换并返回输出路径。 |
| `declaration()` | 可选；返回转换器的设置控件和转换页控件声明。 |
| `handle_control_event(event)` | 可选；处理控件响应并返回重新发布操作。 |

「文件夹」输出格式由软件强制提供：无论转换器声明了什么，输出格式列表都会包含「文件夹」，未选择输入时默认使用它。如果转换器只产出单个文件，软件会把它收进结果文件夹。

### 控件协议

转换器加载时会向软件提交两组声明，定义在 `converters/controls.py`：

1. **设置页控件**：由 Qt 提供，转换器用 `SettingSpec` 声明控件类型和参数。支持的控件类型包括滑块、数字框、下拉框、复选框、单行文本框和按钮。按钮可以声明 `action="open_file"` 和 `target`，由软件打开指定文件；例如 `deb2arch` 插件在「依赖处理」分类中申请了「打开映射表文件」按钮。
2. **转换页预制控件**：由软件本体提前做好，转换器用 `PageControlSpec` 选择显示哪些控件，并提交每个控件的参数。当前预制控件包括源文件选择、输出格式与位置、软件包信息、依赖映射关系、转换进度、日志与输出目录按钮、压缩等级。

控件响应通过 `ControlEvent` 交给转换器处理。转换器可以返回 `ControlRepublish` 操作：

- `ControlRepublish.delete(id)`：删除指定控件；
- `ControlRepublish.upsert(id, params)`：添加控件；如果控件已经存在，则修改它的参数。

软件收到操作后会立即更新对应页面。设置页的动态分类和控件由转换器声明生成，声明变化时会重建。

## 设置页控件与注册来源

设置页由软件本体提供页面框架，具体设置控件按注册方分为两类：

| 分类 | 控件 | 类型 | 注册方 |
| --- | --- | --- | --- |
| 外观 | 主题下拉框（`themeCombo`） | 下拉框 | 软件本体（`ui/settings_page.ui`） |
| 外观 | 控件大小滑块（`controlSizeSlider`） | 滑块 | 软件本体（`ui/settings_page.ui`） |
| 外观 | 控件大小数值（`sizeValueLabel`） | 文本标签 | 软件本体（`ui/settings_page.ui`） |
| 外观 | QSS 路径（`qssPathLabel`） | 文本标签 | 软件本体（`ui/settings_page.ui`） |
| 外观 | 导入 QSS（`importQssButton`） | 按钮 | 软件本体（`ui/settings_page.ui`） |
| 外观 | 清除 QSS（`clearQssButton`） | 按钮 | 软件本体（`ui/settings_page.ui`） |
| 外观 | 转换器顺序列表（`converterOrderList`） | 列表 | 软件本体（`SettingsPage._build_order_group`） |
| 外观 | 上移 / 下移（`moveUpButton` / `moveDownButton`） | 按钮 | 软件本体（`SettingsPage._build_order_group`） |
| 转换器 | 转换器信息分组和字段 | 只读信息 | 软件本体渲染，内容来自各转换器的 `converter.json` |
| 目录管理 | 打开转换器所在位置（`openConvertersButton`） | 按钮 | 软件本体（`SettingsPage._build_directory_page`） |
| 目录管理 | 打开设置文件（`openSettingsFileButton`） | 按钮 | 软件本体（`SettingsPage._build_directory_page`） |
| 压缩等级 | 压缩等级（`compression_level`） | 滑块 | `deb2arch` 转换器（`provide_settings()`） |
| 依赖处理 | 未映射依赖（`unmapped_deps`） | 下拉框 | `deb2arch` 转换器（`provide_settings()`） |
| 依赖处理 | 打开映射表文件（`open_dependency_map`） | 按钮 | `deb2arch` 转换器（`provide_settings()`） |
| 输入法 | 为 Electron 应用添加 Wayland 输入法参数（`electron_wayland_ime`） | 复选框 | `deb2arch` 转换器（`provide_settings()`） |

转换器分类下的信息页由软件本体生成，但其中显示的转换器名称、版本、开发者、许可证等字段来自转换器自己的 `converter.json`。动态分类中的每个控件都来自转换器的 `SettingSpec` 声明，软件本体只负责渲染。

## 设置与数据文件

- `config/settings.json`：主程序的运行时设置，包括主题、控件缩放、自定义 QSS 路径和转换器顺序。
- `app/info/info.json`：软件自身的版本、开发者、邮箱、许可证和简介，是发布所需的元信息。
- `converters/data/deb_arch_deps.json`：转换器使用的内置依赖映射表，是转换功能所需的数据文件。
- `converters/impl/<转换器id>/data/settings.json`：转换器自己的运行时设置，首次修改设置时生成。
- `converters/impl/<转换器id>/converter.json`：转换器配置和元信息。
- `~/.config/softpkg-converter/deb_arch_deps.user.json`：可选的用户依赖映射表。

`config/` 和转换器的 `data/` 目录属于运行时数据，发布时不依赖其中的内容；删除后程序会在需要时重新创建。

## 自定义 QSS

样式表使用 Qt 官方 QSS 语法，文件后缀为 `.qss`。在「设置 → 外观 → 主题（QSS 样式表）」中导入，导入的规则会追加在内置样式之后；切换浅色/深色或调整控件大小时不会丢失。读取时兼容 UTF-8、UTF-8 BOM、UTF-16（带 BOM）和 GBK。

示例文件：`examples/custom.qss`、`examples/orange-theme.qss`、`examples/liquid-glass.qss`。

## 开发

界面文件由 `QUiLoader` 在运行时直接加载，修改 `.ui` 后不需要编译。请保持 `.ui` 中的 `objectName` 不变，因为 `windows/` 中的代码通过名称查找控件。

```bash
.venv/bin/pyside6-designer ui/main_window.ui
.venv/bin/pyside6-designer ui/settings_page.ui
.venv/bin/pyside6-designer ui/convert_page.ui
```

## 许可证

MIT License，见 [`LICENSE`](LICENSE)。
