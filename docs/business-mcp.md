# Synora 专用业务 MCP（独立候选）

复用现有应用 API，MCP Python SDK 2.3.0，工具工厂 `synora.business_mcp.build_server(request)`。核心程序无需安装额外 SDK。工具仅接收业务参数，不接收身份、令牌、URL、任意路径、命令或配置。

| 工具 | 现有接口 |
| --- | --- |
| synora_status | GET /api/me（应用身份与能力，不是服务器版本） |
| synora_rooms | GET /api/rooms |
| synora_members | GET /api/members |
| synora_history | GET /api/messages |
| synora_send | POST /api/messages（请求ID、明确认知选择；返回已保存消息，不是模型完成回执） |
| synora_cognition_status | GET /api/cognition/status |
| synora_cognition_choice | POST /api/cognition/choice（选择或撤销） |
| synora_review | GET /api/settings/cognition |
| synora_review_decide | POST /api/settings/cognition（仅明确用户决定、当前审核摘要） |

可信宿主必须按每次调用绑定真实认证用户并通过现有应用认证、房间权限、独立认知授权和审核检查；拒绝非成功响应，不重试未知写入，不接受工具指定身份，不转发 MCP 访问令牌作为下游凭据。下游身份经独立业务适配器核验；真实远程 OAuth 和用户绑定须在部署后验收。合成测试的认证和传输仅限本地隔离测试，不用于生产。MCP 不直接调用模型，不增加数据表，不访问密钥，不执行服务器管理或迁移。发布状态和版本维护未接入：现有应用没有对应安全业务端点，需另行审查受支持的流程；不得把新 MCP 用作绕过此前正式迁移拦截的入口。当前不是已安装插件或已上线功能。

## HTTP 与身份候选

`business_mcp_http.build_http_app` 使用官方 SDK Streamable HTTP（无状态），逐请求验证现有 AccessIdentity 签名断言，工具调用前重新验证，并交由同一 Access 应用的现有本地 API 重新核验；仅固定回环地址，不转发 OAuth bearer，不跨 Access 应用传递断言。必须由独立管理员核验同一应用/受众及可信边缘路由。Cloudflare Managed OAuth 可在边缘负责用户授权与发现（https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/managed-oauth/）。当前仅未挂载候选，无公网地址、无真实 OAuth 流程验证、无生产 Access 配置变更。禁止把其他应用的 token 当作此服务凭据。原接口授权和确认仍有效，实际撤销时效取决于边缘策略与 JWT 到期；必须验收。

## 独立受众候选（推荐替代原同应用模式）

business_access.BusinessAccessIdentity 复用原签名验证，要求同一可信 issuer、独立 audience、原已认证成员映射的子集，拒绝包含多个受众的业务断言。可信宿主必须提供独立、逐次核对的 authorize(identity) 回调；缺失或失效一律拒绝。原网页验证器及授权完全不变。make_business_handler 只提供上述九种业务方法对应的固定路由，复用原 make_handler 的房间权限、认知准入及审核；不注册模型配置、个人资料、房间管理、自主开关、服务器或发布接口。HTTP 工厂仅把业务签名断言送到同一业务受众的独立本地应用组件，不传给原网站、不转发 OAuth bearer。未安装监听器或边缘路由；没有真实独立 Access 应用、授权回调持久化宿主或真实 OAuth 回执，须独立审查后验收。原同应用模式仅保留为历史隔离测试，不作为生产发布方案。与原受阻迁移无关。

## 独立授权持久化候选

BusinessGrants 提供只读授权回调，复用现有受保护策略文件读取器。绑定固定 issuer、业务 audience 和原成员 ID 范围，每次从独立策略文件读取授权及明确到期时间，删除该成员授权即拒绝后续调用。不存在、内容非法、过期、目录或文件权限不安全均拒绝；原网页权限不变。仅可信管理员可通过正常维护流程管理该策略；没有远程写入、授权颁发或管理工具。当前没有正式策略文件或用户授权页，测试使用合成数据；尚需独立宿主集成与真实 OAuth 验收。

## 组合宿主候选

business_host.business_host 是供已受信宿主显式使用的生命周期绑定：读取受保护业务宿主策略，连接独立授权、签名身份、固定业务路由及 MCP HTTP。只创建临时回环业务监听，不初始化 Store、认知、模型或原网站；外层 ASGI 服务及边缘 OAuth 尚未安装。已有 live/choices 必须与原网站存储一致，原 activation 生命周期锁由可信宿主负责。每次调用核验原宿主策略未变及独立授权仍有效；修改宿主策略需要重新审阅和启动。没有发布、服务器管理或迁移工具。

## 正式网页宿主接线

在受审的现有 Synora 网页服务启动参数中同时指定 `--business-mcp-policy` 和 `--business-mcp-port`。仅允许现有 HTTPS Access 认证和 live 聊天启用，且 MCP 端口须与网页端口不同。启动环境需安装与 CI 相同的 MCP SDK。监听器与网页同生命周期，复用当前 live、认知选择和审核对象；结构化模式继续使用原 activation 锁。MCP 启用参数不启用结构化模式，也不执行迁移。两个参数均省略时继续只启动网页。

由受权管理员安装受保护的业务策略及 `synora-business-grants.json`。策略的 origin 为独立 HTTPS 主机，identity 使用原可信 issuer、独立 Access audience 和原成员映射子集；grants 记录该受众下的成员 ID 及 Unix 秒到期时间。撤权通过原子更新策略移除成员，下一请求及工具操作仍须通过现有权限检查。

边缘应用只应路由独立主机的 MCP 资源，按 Cloudflare Managed OAuth 的要求为该应用配置发现及授权。验证独立 audience、真实签名断言、原网站会话隔离、客户端 OAuth 注册和回调后，才向用户提供该主机的 `/mcp` 注册地址。真实模型和认知审核按宿主已获批准的能力验收。
