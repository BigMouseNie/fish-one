# Fish One

Fish One 是一个可自托管的 Android 一对一 AI 私聊应用。手机负责聊天、状态展示和消息提醒，Linux 服务器负责保存对话、调用模型、管理记忆和生成日记。打包电脑可以关机。

当前客户端版本为 **0.2.8**，支持 Android 8.0 及以上。建议使用更新过的 Android System WebView。一个服务实例对应一个人的固定私聊会话。持有同一访问码的设备共享这个会话。

## 能做什么

- **聊天**　文字和表情、历史消息、重试去重、后台新消息通知。点击聊天右上角查看心境各维度。
- **潮汐**　查看作息、心境、约定与日记，配置主动联系。
- **潮笺**　查看记忆统计和最近检索。开启明细后可按主题或编号查看可见记忆。
- **设置**　编辑角色卡，配置插件、后台提醒和页面明暗风格。切换访问码会清理本机缓存，服务器记录保留。

手机通过 HTTPS 连接 Nginx，Nginx 把 `/one/` 转发到仅监听回环地址的 Python 服务。服务通过 AstrBot 的平台适配器处理消息。手机在前台和后台分别使用 WebView 和 Android 前台服务进行长轮询。

## 目录和依赖

| 路径 | 用途 |
| --- | --- |
| [android/](android/) | WebView 容器、通知、聊天、设置、插件页面适配和签名打包 |
| [server/app.py](server/app.py) | 登录、会话、消息、模型、AstrBot 生命周期 |
| [server/extensions.py](server/extensions.py) | 插件接口、角色卡、设置、日记 |
| [server/setup_plugins.py](server/setup_plugins.py) | 下载和校验两个上游 Release，初始化全新实例 |
| [deploy/](deploy/) | systemd、Nginx、环境文件模板和初始化工具 |
| [tests/](tests/) | 访问码和插件安装测试 |

### 上游项目

| 项目 | 固定版本 | 使用方式 |
| --- | --- | --- |
| [AstrBot](https://github.com/AstrBotDevs/AstrBot) | [4.30.5](https://pypi.org/project/AstrBot/4.30.5/) | Python 依赖，服务端使用其内部接口 |
| [潮汐 Fish Tide](https://github.com/jxy1761-bit/astrbot_plugin_fish_tide) | [v1.1.0](https://github.com/jxy1761-bit/astrbot_plugin_fish_tide/releases/tag/v1.1.0) | 作息、心境、主动联系和页面 |
| [潮笺 Fish Recall](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall) | [v1.0.1](https://github.com/jxy1761-bit/astrbot_plugin_fish_recall/releases/tag/v1.0.1) | 记忆、检索和页面 |

仓库只包含 Fish One 的接入和适配代码。两个插件均来自其作者发布的 ZIP，安装脚本验证固定的 SHA-256。手机打包时读取上游页面，对构建副本应用界面适配，并把各自的 LICENSE 放入 APK。两个插件附带 AGPL-3.0 许可文本。发布二进制或向他人提供服务前，请阅读各上游的许可证并落实相应的署名、许可和源码提供要求。

## 一、部署服务端

以下以 **全新的 Ubuntu 24.04 x86_64 主机、Python 3.12、systemd、Nginx** 为例。需要一个已解析到服务器的域名、受手机信任的 HTTPS 证书和 DeepSeek API Key。示例域名 `chat.example.org` 请全程替换。服务器需要能访问 PyPI、GitHub Release 和模型接口。

### 1. 安装代码和依赖

将源码解压到服务器，进入含有 README.md 的目录。以下 Linux 命令使用有 sudo 权限的账号。服务进程使用独立账号。已有实例请直接看[升级与备份](#升级与备份)。

```bash
sudo apt update
sudo apt install -y python3.12-venv python3-dev build-essential nginx ca-certificates curl
sudo useradd --system --user-group --home-dir /opt/fishone --no-create-home --shell /usr/sbin/nologin fishone
sudo install -d -o root -g fishone -m 0750 /opt/fishone
sudo install -d -o fishone -g fishone -m 0700 /opt/fishone/data /opt/fishone/.cache
sudo install -m 0644 server/app.py server/extensions.py server/setup_plugins.py \
  server/persona.example.md server/requirements.txt /opt/fishone/
sudo python3.12 -m venv /opt/fishone/venv
sudo /opt/fishone/venv/bin/python -m pip install -U pip
sudo /opt/fishone/venv/bin/python -m pip install -r /opt/fishone/requirements.txt
sudo /opt/fishone/venv/bin/python -m pip check
```

### 2. 初始化访问码和插件

在私人终端运行下面的命令。第一条会隐藏输入的 DeepSeek API Key，创建仅所有者可读写的环境文件，并仅在当前终端显示一次随机访问码。把访问码保存到密码管理器。文件只存访问码的摘要，已有文件不会被覆盖。

```bash
sudo python3.12 deploy/init_env.py /etc/fishone.env
sudo -u fishone -H sh -c 'cd /opt/fishone && venv/bin/python setup_plugins.py server'
```

默认人格 ID 为 `fishone`。若要自定义，请在初始化插件前修改 `/etc/fishone.env` 的 `FISH_PERSONA_ID`，并在上面第二条命令的 `server` 后追加 `--persona 相同的ID`。安装脚本只用于首次配置，检测到已有插件、配置或消息库时会退出。

第一次启动会读取 [persona.example.md](server/persona.example.md)。也可以在启动前把自定义的 UTF-8 文本放到 `/opt/fishone/persona.md`，确保服务账号可读。之后角色卡由 AstrBot 数据库管理，请在手机设置中编辑。

### 3. 启动和检查

```bash
sudo install -m 0644 deploy/fishone.service /etc/systemd/system/fishone.service
sudo systemctl daemon-reload
sudo systemctl enable --now fishone
sudo systemctl status fishone --no-pager
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:19451/messages
```

首次启动可能需要一点时间。未带会话的请求应返回 **401**。如果连接失败，请在本机查看 `sudo journalctl -u fishone -n 80 --no-pager`，确认依赖、插件和文件权限。不要公开未经脱敏的日志。

### 4. 配置 HTTPS

仅向手机开放 HTTPS。不要将应用端口或管理面板直接暴露到公网。以下命令安装限流规则与路由片段，适用于 Ubuntu 默认的 Nginx 目录结构。

```bash
sudo install -m 0644 deploy/limits.conf /etc/nginx/conf.d/fishone-limits.conf
sudo install -m 0644 deploy/nginx.conf /etc/nginx/snippets/fishone.conf
```

已配置 HTTPS 的域名，只需在对应的 `server` 块中加入 `include /etc/nginx/snippets/fishone.conf;`。新站点先使用证书提供商签发的证书，例如通过 [Certbot](https://certbot.eff.org/) 取得证书，再按实际路径创建 `/etc/nginx/conf.d/fishone-site.conf`。

```nginx
server {
    listen 443 ssl;
    server_name chat.example.org;
    ssl_certificate /etc/letsencrypt/live/chat.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/chat.example.org/privkey.pem;
    include /etc/nginx/snippets/fishone.conf;
    location / { return 404; }
}
```

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -sS -o /dev/null -w '%{http_code}\n' https://chat.example.org/one/messages
```

外网检查也应返回 **401**。若返回 502，检查 systemd 状态和上游端口。若返回 404，检查域名和路由。不要关闭证书校验。已有 Nginx 配置时，确保 `limits.conf` 只在 `http` 层加载一次，避免重复定义限流区。

### 可选配置

环境变量见 [fishone.env.example](deploy/fishone.env.example)。使用 `sudoedit /etc/fishone.env` 修改，之后运行 `sudo systemctl restart fishone`。

| 变量 | 作用 |
| --- | --- |
| `DEEPSEEK_API_KEY`、`FISH_CHAT_MODEL` | 对话密钥和模型名称，默认使用 deepseek-v4-flash。确认账号有该模型的调用权限 |
| `FISH_OWNER_HASH` | 访问码去掉半角连字符、转大写并以 UTF-8 编码后的 SHA-256 小写十六进制摘要 |
| `FISH_PERSONA_ID` | 服务与两个插件初始绑定的人格 ID |
| `FISH_PORT` | 本机监听端口，修改时同步调整 Nginx |
| `FISH_PANEL` | 默认 0。手机使用不需要 AstrBot 管理面板。启用面板还需要单独准备相应版本的前端和管理账号 |
| `FISH_EMBED_KEY`、`FISH_EMBED_URL`、`FISH_EMBED_MODEL` | 可选的千问向量接口密钥、OpenAI 兼容 API 根地址和模型，要求支持 1024 维 |

不开启向量检索也可以使用文字检索。配置向量服务后，在手机设置中启用向量检索、保存并测试连接。主动联系、记忆明细、自动日记默认关闭。自动日记需要先开启日记阅读。服务端使用北京时间。

## 二、构建 Android 客户端

在 Windows 上使用 Python 3.12、JDK 21 和 [Android SDK](https://developer.android.com/tools/sdkmanager)。在 Android Studio 的 SDK Manager 安装 **Android SDK Platform 35** 和 **Build-Tools 35.0.0**。若使用命令行，可运行 `sdkmanager "platforms;android-35" "build-tools;35.0.0"`。在 PowerShell 中设置 `JAVA_HOME` 为 JDK 根目录，`ANDROID_HOME` 为 SDK 根目录。

在项目根目录执行以下命令。将示例域名换成上面验证通过的域名，只填写主机名，省略协议、端口和路径。

```powershell
py -3.12 -m venv .local/build-env
.\.local\build-env\Scripts\python.exe -m pip install -r android/requirements.txt
.\.local\build-env\Scripts\python.exe server/setup_plugins.py android
Set-Content -Path .local/cloud-host -Value 'chat.example.org' -Encoding ascii
.\build.bat init
```

初次构建会自动下载并校验 [Eclipse 编译器 ECJ 3.38.0](https://repo.maven.apache.org/maven2/org/eclipse/jdt/ecj/3.38.0/)。网络受限时可自行将 `ecj-3.38.0.jar` 放到 `.local/sdk/ecj.jar`。构建工具在本机生成签名，验证签名后输出 `大肥鱼.apk`。安装后输入初始化时生成的访问码。

- 仅首次为全新应用生成签名时使用 `.\build.bat init`。以后运行 **`.\build.bat`**。签名文件缺失时普通构建会停止，避免意外换签。
- 签名文件位于 `.local/android/android-signing.dpapi`，由 Windows DPAPI 保护。保留原 Windows 用户环境，单独拷贝此文件到另一台机器并不保证可恢复。不要公开签名文件。
- 默认使用仓库自带的鱼形图标。可在本地放置自有的正方形 `android/avatar.jpg` 后重新构建。
- APK 内含目标域名。更换域名或修改手机界面需要重新打包。手机通知需要允许系统通知和横幅，系统强制停止应用后需重新打开。

### GitHub 下载受限时

从上方两个 Release 页下载发布者上传的这两个文件，保留原文件名，放在同一个目录。GitHub 自动生成的 Source code 压缩包不能替代发布包。

- `astrbot_plugin_fish_tide-1.1.0.zip`
- `astrbot_plugin_fish_recall-1.0.1.zip`

在插件安装命令末尾追加 `--archives 目录路径` 即可。例如在服务器的 `/opt/fishone` 目录下以服务账号运行 `venv/bin/python setup_plugins.py server --archives /path/to/archives`。Windows 构建端运行 `py -3.12 server/setup_plugins.py android --archives .local/archives`。两种方式都校验相同的 SHA-256。服务账号必须能读取压缩包。

## 验证和维护

### 基本检查

```bash
python -m compileall -q server android deploy
python -m unittest discover -s tests -v
```

测试使用 Python 标准库。设置环境变量 `FISH_ARCHIVES` 指向两个发布包所在目录可启用完整插件安装测试。测试不连接真实私聊。上线后建议在自己的测试实例检查登录、切页、记忆、设置和通知。实际发送消息可能产生费用和持久记录。

### 升级与备份

1. 停止目标服务，备份整个 `/opt/fishone/data`、代码、环境文件和自定义角色卡。备份应限制访问。使用在线备份时需确保 SQLite 数据一致。
2. 对照版本变化更新 Python 代码和依赖。不要对已有数据目录重复执行初始化。插件升级需要单独核对配置格式、前端适配和数据迁移。
3. 若修改了 systemd 单元，运行 `sudo systemctl daemon-reload`。启动服务并重复本机与 HTTPS 检查。失败时还原同一份备份。
4. 发布客户端更新前递增 `android/AndroidManifest.xml` 的版本号，使用原签名运行 `.\build.bat` 并覆盖安装。

### 隐私与安全

- 访问码等同于私聊访问权限。退出会清除本机缓存和当前会话，不会删除服务端记录。更换访问码后，原有会话仍可能有效。如需让所有设备重新登录，先停止服务，备份并清空 `data/mobile.sqlite` 的 `sessions` 表。
- `data/mobile.sqlite` 存储消息和会话摘要，`data/data_v4.db` 保存 AstrBot 数据，`data/config`、`data/plugin_data` 和 `data/workspaces` 保存配置、记忆和日记。服务器管理员能够访问这些数据。
- 消息、角色设定及相关上下文可能发送给模型提供商。启用向量检索会将相关文本发送给向量服务。通知预览可能显示消息内容。
- 请勿提交 `.local/`、环境文件、私人角色卡、数据库、密钥、日志或构建产物。仓库采用文件白名单，新加源码时请同步检查 `.gitignore` 和 `git status`。
