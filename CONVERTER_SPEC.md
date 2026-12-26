# 软件包转换器编写规范

本文规定如何为“软件包转换器”编写一个独立转换器插件。转换器与软件本体分离：软件本体负责窗口、控件、设置存储、文件选择和进度展示；转换器负责格式识别、包信息读取、格式转换以及控件协议中的业务决策。

## 1. 基本原则

1. 转换器不得直接创建或操作 Qt 窗口。
2. 转换器不得依赖具体的 `windows/` 或 `ui/` 文件。
3. 转换逻辑必须集中在自己的插件目录中。
4. 设置页控件由转换器声明，软件本体负责渲染。
5. 转换页控件由软件本体预制，转换器只声明需要哪些控件及其参数。
6. 用户操作控件后，软件本体把事件交给转换器；转换器可以返回控件重新发布操作。
7. 转换器的配置、代码和运行时设置必须与其他转换器隔离。
8. 外部输入必须经过校验，不能因为转换器方便而关闭归档安全检查。

## 2. 插件目录结构

每个转换器使用一个独立目录：

```text
converters/impl/<converter_id>/
├── __init__.py          # 导出 CONVERTER 和插件公开函数
├── __main__.py          # 可选：命令行入口
├── converter.py         # 转换器实现
├── converter.json       # 插件元信息
└── data/                # 运行时生成的插件设置，不放源代码
    └── settings.json
```

`data/` 目录由程序运行时创建。发布源码时可以不携带 `data/settings.json`，程序首次保存设置时会自动创建。

## 3. `converter.json` 规范

配置文件必须是 UTF-8 编码的 JSON 对象，至少包含以下字段：

```json
{
  "id": "deb2arch",
  "name": "deb 转 Arch Linux",
  "description": "将 Debian 软件包转换为 Arch Linux 软件包。",
  "module": "converters.impl.deb2arch",
  "implemented": true,
  "version": "1.0.0",
  "release_date": "2026-12-13",
  "developer": "github sxhtxa",
  "developer_email": "developer@example.com",
  "website": "",
  "license": "MIT",
  "category": "软件包格式转换",
  "source_formats": ["deb"],
  "target_formats": ["pkg.tar.zst"],
  "changelog": []
}
```

字段说明：

| 字段 | 必需 | 说明 |
| --- | --- | --- |
| `id` | 是 | 全局唯一的转换器 ID，只使用稳定的 ASCII 标识。 |
| `name` | 是 | 在主界面和设置页显示的名称。 |
| `description` | 是 | 转换器功能简介。 |
| `module` | 是 | Python 模块路径。 |
| `implemented` | 是 | 只有真正可用时才设为 `true`。 |
| `version` | 建议 | 转换器自己的版本。 |
| `release_date` | 建议 | 发布日期。 |
| `developer` | 建议 | 开发者或组织名称。 |
| `developer_email` | 可选 | 联系邮箱。 |
| `website` | 可选 | 项目主页。 |
| `license` | 建议 | 许可证名称。 |
| `category` | 可选 | 主界面转换器分类。 |
| `source_formats` | 是 | 可接受的输入格式，不带点号。 |
| `target_formats` | 是 | 默认输出格式，不包含软件强制提供的“文件夹”。 |
| `changelog` | 可选 | 版本变更记录数组。 |

## 4. Python 实现接口

实现类必须继承 `converters.base.PackageConverter`，并导出一个名为 `CONVERTER` 的实例：

```python
from pathlib import Path

from converters.base import PackageConverter, ProgressCallback
from converters.registry import ConverterInfo


class ExampleConverter(PackageConverter):
    info = ConverterInfo(
        id="example",
        name="示例转换器",
        source="src",
        target="dst",
        description="示例转换器。",
        module="converters.impl.example",
        implemented=True,
    )

    def source_formats(self) -> list[str]:
        return ["src"]

    def output_formats(self, source: Path | None = None) -> list[str]:
        return ["dst"]

    def convert(
        self,
        source: Path,
        destination: Path,
        progress: ProgressCallback | None = None,
        workdir: Path | None = None,
        options: dict | None = None,
    ) -> Path:
        # 实现真正的转换逻辑
        raise NotImplementedError


CONVERTER = ExampleConverter()
```

### 4.1 `source_formats()`

返回转换器能够接受的输入格式列表。格式不带点号，例如：

```python
def source_formats(self) -> list[str]:
    return ["deb"]
```

输入文件必须在转换开始前再次校验，不能只依赖文件选择框的过滤结果。

### 4.2 `output_formats(source=None)`

返回转换器支持的输出格式。软件本体会自动追加 `folder`（显示为“文件夹”），转换器不需要声明它。

- `source is None`：尚未选择输入文件，返回通用候选格式；
- `source` 有值：可以根据具体文件返回更精确的格式列表；
- 不要返回空字符串、重复格式或 `folder`。

### 4.3 `validate(source)`

基类默认检查源文件是否存在。转换器可以重写它，补充格式、结构和版本校验，但必须保留清晰的错误信息。

### 4.4 `inspect(source)`

这是可选接口。实现后返回 `PackageInspection`，用于转换页展示包信息和依赖映射：

```python
from converters.inspect import PackageInspection


def inspect(self, source: Path) -> PackageInspection:
    ...
```

不得在 `inspect()` 中执行真正的转换或修改源文件。读取失败应抛出可读异常，由软件本体显示给用户。

### 4.5 `convert(...)`

`convert()` 是唯一负责实际转换的方法。

参数含义：

- `source`：已经通过输入校验的源文件；
- `destination`：输出目录；
- `progress`：可选进度回调，签名为 `progress(percent, message)`；
- `workdir`：临时工作目录；
- `options`：本次转换的临时参数，不应自动写回设置文件。

转换器应当：

1. 在开始时校验源文件；
2. 创建需要的输出目录；
3. 使用 `workdir` 存放临时文件；
4. 对大文件分块处理并报告进度；
5. 转换成功时返回最终产物路径；
6. 失败时抛出包含原因的异常；
7. 不覆盖用户没有选择的文件；
8. 清理自己创建的临时文件。

进度建议覆盖 `0` 到 `100`，消息应说明当前正在执行的阶段。

## 5. 设置页控件声明

设置页控件由 Qt 和软件本体提供，转换器使用 `SettingSpec` 声明。设置页的分类不是写死的，`SettingSpec.category` 不存在时软件会自动创建分类。

### 5.1 支持的控件类型

| 类型 | `widget` | 用途 |
| --- | --- | --- |
| 滑块 | `slider` | 在数值范围内拖动选择。 |
| 数字框 | `spinbox` | 输入或微调数值。 |
| 下拉框 | `combobox` | 从候选项中选择。 |
| 复选框 | `checkbox` | 表示启用或关闭。 |
| 单行文本框 | `lineedit` | 输入文本。 |
| 按钮 | `button` | 请求软件执行一个声明动作，例如打开文件。 |

### 5.2 普通设置声明

```python
from converters.settings_spec import SettingSpec


def provide_settings() -> list[SettingSpec]:
    return [
        SettingSpec.int_range(
            key="compression_level",
            title="压缩等级",
            default=3,
            minimum=1,
            maximum=19,
            category="压缩等级",
            description="数值越大压缩率越高，但速度越慢。",
            suffix=" 级",
        ),
        SettingSpec.choice(
            key="unmapped_deps",
            title="未映射依赖",
            default="keep",
            options=[
                ("skip", "跳过"),
                ("keep", "保留原名（默认）"),
            ],
            category="依赖处理",
            description="设置未命中依赖映射表时的处理方式。",
        ),
        SettingSpec.boolean(
            key="enable_feature",
            title="启用功能",
            default=False,
            category="通用",
        ),
        SettingSpec.text(
            key="package_suffix",
            title="包名后缀",
            default="",
            category="通用",
        ),
    ]
```

### 5.3 按钮设置声明

按钮不保存设置值，而是声明一个动作：

```python
SettingSpec.button(
    key="open_dependency_map",
    title="打开映射表文件",
    action="open_file",
    target=str(BUILTIN_MAP_PATH),
    category="依赖处理",
    description="打开内置依赖映射表。",
)
```

当前软件支持的按钮动作：

| `action` | 说明 |
| --- | --- |
| `open_file` | 使用系统默认程序打开 `target` 指定的文件。 |

按钮动作同样会作为 `ControlEvent` 交给转换器。插件只能请求动作，软件本体负责执行边界检查和打开文件。

### 5.4 设置存储

设置会按转换器 ID 存放在：

```text
converters/impl/<converter_id>/data/settings.json
```

例如：

```json
{
  "compression_level": 3,
  "unmapped_deps": "skip"
}
```

读取设置时必须使用 `SettingSpec` 的默认值作为缺省值：

```python
from converters.settings_store import read_setting, read_int

level = read_int("deb2arch", "compression_level", 3)
policy = read_setting("deb2arch", UNMAPPED_POLICY_SPEC)
```

## 6. 转换页控件协议

转换页控件由软件本体预制。转换器通过 `ConverterDeclaration` 返回两组声明：

```python
from converters.controls import ConverterDeclaration


def declaration(self) -> ConverterDeclaration:
    return ConverterDeclaration(
        converter_id="example",
        setting_controls=tuple(provide_settings()),
        page_controls=tuple(provide_page_controls()),
    )
```

### 6.1 预制控件

当前软件提供的转换页控件包括：

- `source_choice`：源文件选择；
- `output_choice`：输出格式和位置；
- `package_information`：软件包信息；
- `dependency_mapping`：依赖映射关系；
- `conversion_progress`：转换进度；
- `conversion_actions`：日志、输出目录和开始转换按钮；
- `compression_level`：本次转换的压缩等级。

转换器可以不声明其中某些控件，例如不声明 `dependency_mapping`，软件就不显示依赖映射控件。

### 6.2 控件参数

通用声明：

```python
PageControlSpec(
    id="package_information",
    title="软件包信息",
    description="显示软件包解析结果。",
    visible=True,
    params={
        "title": "软件包信息",
        "fields": ["name", "version", "arch"],
    },
)
```

参数要求：

- `id`：控件唯一标识，重新发布时用它定位控件；
- `title`：控件标题；
- `description`：控件说明；
- `visible`：是否显示；
- `params`：控件自己的参数集合。

## 7. 控件事件与重新发布

用户操作控件后，软件本体构造 `ControlEvent` 并交给转换器：

```python
@dataclass(frozen=True)
class ControlEvent:
    id: str
    event: str
    value: Any = None
    params: Mapping[str, Any] = {}
```

常见事件包括：

- `source_choice / path_changed`：源文件变化；
- `output_choice / output_changed`：输出格式或路径变化；
- 设置项 ID / `value_changed`：设置值变化；
- `conversion_actions / clicked`：开始转换按钮响应；
- `package_information / inspection_ready`：包信息读取完成；
- `conversion_progress / progress`：转换进度变化；
- 设置按钮 ID / `clicked`：设置页按钮被点击。

转换器处理事件后返回操作：

```python
from converters.controls import ControlRepublish


def handle_control_event(self, event):
    if event.id == "source_choice" and event.event == "path_changed":
        return (
            ControlRepublish.upsert(
                "output_choice",
                {"path": "", "autoName": True},
            ),
        )
    return ()
```

支持两种操作：

```python
ControlRepublish.delete("dependency_mapping")
ControlRepublish.upsert(
    "package_information",
    {"title": "包详情"},
)
```

- `delete(id)`：删除指定控件；
- `upsert(id, params)`：控件不存在时添加，存在时修改参数。

## 8. 文件与归档安全

转换器处理外部包时必须遵守以下要求：

1. 拒绝绝对路径和包含 `..` 的归档成员；
2. 防止符号链接和硬链接逃逸目标目录；
3. 不直接信任归档中的文件名、控制字段或脚本内容；
4. 不执行源包中的 Debian 维护脚本；
5. 不使用 shell 拼接外部输入；
6. 临时目录应使用 `tempfile` 创建，并在结束时清理；
7. 输出路径必须由软件本体和转换器共同校验；
8. 目标文件已存在时，必须明确处理策略，不能静默覆盖用户文件；
9. 进度回调和日志中不得写入密钥、密码或其他敏感信息。

## 9. 命令行入口

如果提供命令行入口，应放在插件目录的 `__main__.py` 中：

```bash
.venv/bin/python -m converters.impl.<converter_id> source.deb -o output-directory
```

命令行入口应复用转换器类，不要复制另一套转换逻辑。错误应返回非零退出码，并把原因输出到标准错误或标准输出中的清晰错误信息。

## 10. 发布前检查清单

- [ ] `converter.json` 的 `id`、模块路径、输入格式和输出格式正确；
- [ ] 转换器已注册并且 `implemented` 状态正确；
- [ ] `source_formats()`、`output_formats()` 和 `convert()` 已实现；
- [ ] 输入文件不存在、格式错误、归档损坏时会给出清晰错误；
- [ ] `inspect()` 不会修改源文件；
- [ ] 设置项都通过 `provide_settings()` 声明；
- [ ] 设置项有合理默认值和分类；
- [ ] 按钮控件的动作和目标路径经过检查；
- [ ] 转换页只使用软件本体提供的预制控件；
- [ ] 控件事件和重新发布操作使用 `ControlEvent` / `ControlRepublish`；
- [ ] 大文件转换有持续进度；
- [ ] 临时文件会清理；
- [ ] 不执行源包维护脚本；
- [ ] 使用 `python -m py_compile` 检查全部 Python 文件；
- [ ] 在干净环境中测试安装和转换。
