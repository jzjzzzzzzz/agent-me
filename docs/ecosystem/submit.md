# Join the Agent-Me ecosystem

[Directory](README.md) · [中文投稿指南](#中文投稿指南) · [Badge](#built-with-agent-me-badge)

## Submit a listing

1. **Check the directory first.** One entry per project. Group work from the same team; mention your affiliation, commercial interests and related entries. A new adapter for an existing project usually belongs in its current entry.
2. **Choose one route.** [Open the ecosystem form](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml) for a listing, correction or removal. No code change is needed. If the form is unavailable, use [these fields](../../.github/ISSUE_TEMPLATE/ecosystem.yml) in a regular issue. Or open a focused documentation PR directly. An idea without working evidence belongs in [Discussions](https://github.com/jzjzzzzzzz/agent-me/discussions/categories/show-and-tell).
3. **For a PR**, edit the [English](README.md) and [Simplified Chinese](README.zh-CN.md) directories together. Use the closest category and the format below. Link an existing submission if any. Do not change the front-page selection or add a logo. Run `make docs`, check external links and describe what you actually verified in the [PR template](../../.github/pull_request_template.md). For another repository named `agent-me`, ask a maintainer to check its lineage and the scoped allowlist in [check_docs.py](../../scripts/check_docs.py); do not bypass the owner check.

```text
Project name and maintainer · category · status
Repository / demo: public URL, version or commit
Description: the specific problem and outcome
How it uses Agent-Me: endpoint, code lineage or cited material
Evidence: primary link, test or reproduction, limits, date checked
Boundaries: reads/writes, data destinations, consent, license, fees, affiliation
```

## How we review

- **Identity and relevance.** Check the original author and source. For an integration, show an actual call or working change. For a fork, identify the delta. An unchanged fork, backlink, waitlist or referral campaign is not a project. A genuine article, dataset or index belongs under resources only.
- **Evidence determines status.** Source code supports *experimental*. A maintainer's dated test with scope and results supports *reported run*. A pilot or priced workflow is a *prototype*. Only public, attributable evidence of ongoing real-world operation supports *production*. Name the environment and limits. A star count, merged PR or screenshot alone proves none of that.
- **Safety and maintenance.** Use synthetic inputs. Never post tokens, private journals, raw traces or customer data. Document permissions, remote processing, fees and ownership. Reviewers can request changes, decline unsupported claims, downgrade a status or remove stale, unsafe or misleading entries. Corrections and removal requests use the same form. Report security issues [privately](../../SECURITY.md).
- **Independence.** A listing or badge does not imply endorsement, security review, compatibility, partnership or support. Third parties own their services, terms and data practices. No badge, payment or reciprocal link is required. Maintainers select a few reproducible examples for the README separately.

## 中文投稿指南

1. **先查重。** 每个项目一条，同一团队的工作集中说明。披露你和项目的关系、商业利益及关联条目。已有项目新增适配器时优先补充原条目。
2. **任选一种途径。** 用[生态表单](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml)申请收录、更正或下架，无需提交代码。表单不可用时可按[这些字段](../../.github/ISSUE_TEMPLATE/ecosystem.yml)开普通 Issue。也可直接提文档 PR。没有运行证据的想法可先在[讨论区](https://github.com/jzjzzzzzzz/agent-me/discussions/categories/show-and-tell)交流。
3. **提交 PR。** 同步更新[英文](README.md)与[简体中文](README.zh-CN.md)目录，写明项目名、维护者、分类、状态、仓库或演示、简介、如何使用 Agent-Me、证据和核查日期。补充权限、数据去向、许可与费用。关联已有投稿，不直接改首页精选或添加标志。运行 `make docs`，检查外链，并在 [PR 模板](../../.github/pull_request_template.md)说明实际验证内容。同名衍生仓库由维护者核对来源并审核[限定范围的名单](../../scripts/check_docs.py)，不要绕开归属检查。
4. **按证据定级。** 代码只能证明实现；注明日期、范围和结果的维护者测试可标为有运行记录；试点或报价流程属于原型。只有可归属、公开且能说明实际持续运行环境和范围的证据才支持生产部署。星标、合并记录或截图不能单独证明落地。分支须说明差异；文章、数据集和索引归入资源，不计作应用。原样复制、导流和候补登记不收录。
5. **保护隐私。** 用虚构输入复现，不贴密钥、私人日记、原始轨迹或客户资料。注明权限、外发、授权及关联关系。维护者可要求补证、拒绝、降级或移除失效、不安全及误导性条目。安全问题请[私密报告](../../SECURITY.md)。

收录和徽章均不表示背书、通过安全审核、兼容性认证、合作或支持。第三方自行负责服务、条款和数据处理。不要求付费、挂徽章或互换链接。首页由维护者另行精选可核查的案例。

## Built with Agent-Me badge

[![Built with Agent-Me](../assets/built-with-agent-me.svg)](https://github.com/jzjzzzzzzz/agent-me)

If your project uses Agent-Me, save the [SVG](../assets/built-with-agent-me.svg) next to **your README** as `built-with-agent-me.svg`. Pick one snippet. The image stays in your repository; only the link points back to Agent-Me.

如果项目确实使用了 Agent-Me，可自愿将 [SVG](../assets/built-with-agent-me.svg) 保存到自己 README 的同级目录，文件名为 `built-with-agent-me.svg`。下面任选一种写法，图片由你的仓库托管。

**Markdown**

```markdown
[![Built with Agent-Me](./built-with-agent-me.svg)](https://github.com/jzjzzzzzzz/agent-me)
```

**HTML**

```html
<a href="https://github.com/jzjzzzzzzz/agent-me">
  <img src="./built-with-agent-me.svg" alt="Built with Agent-Me" width="174" height="28">
</a>
```
