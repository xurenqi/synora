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

可信宿主必须按每次调用绑定真实认证用户并通过现有应用认证、房间权限、独立认知授权和审核检查；拒绝非成功响应，不重试未知写入，不接受工具指定身份，不转发 MCP 访问令牌作为下游凭据。远程 HTTP/OAuth 与下游用户绑定尚未实现或验收，禁止直接将工具工厂暴露到公网。合成测试的认证和传输仅限本地隔离测试，不用于生产。MCP 不直接调用模型，不增加数据表，不访问密钥，不执行服务器管理或迁移。发布状态和版本维护未接入：现有应用没有对应安全业务端点，需另行审查受支持的流程；不得把新 MCP 用作绕过此前正式迁移拦截的入口。当前不是已安装插件或已上线功能。

## HTTP 与身份候选

`business_mcp_http.build_http_app` 使用官方 SDK Streamable HTTP（无状态），逐请求验证现有 AccessIdentity 签名断言，工具调用前重新验证，并交由同一 Access 应用的现有本地 API 重新核验；仅固定回环地址，不转发 OAuth bearer，不跨 Access 应用传递断言。必须由独立管理员核验同一应用/受众及可信边缘路由。Cloudflare Managed OAuth 可在边缘负责用户授权与发现（https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/managed-oauth/）。当前仅未挂载候选，无公网地址、无真实 OAuth 流程验证、无生产 Access 配置变更。禁止把其他应用的 token 当作此服务凭据。原接口授权和确认仍有效，实际撤销时效取决于边缘策略与 JWT 到期；必须验收。
