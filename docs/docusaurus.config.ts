import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';
import {remarkVersionPlaceholder} from 'duckfn-docs-kit/remark';
import {remarkMermaid} from 'duckfn-docs-kit/mermaid/remark';
import {dfkExtensions} from 'duckfn-docs-kit/sql/extensions';
import {dfkTocToggle} from 'duckfn-docs-kit/toc-toggle/plugin';
import {EXTENSION_VERSION} from './extension-version';
import {rehypeColorSwatch} from 'duckfn-docs-kit/color-swatch/rehype';

// This runs in Node.js - Don't use client-side code here (browser APIs, JSX...)

// Same scaffold as duckfn-kuva/docs: only the project-specific values below
// (REPO_URL, title/tagline, baseUrl, navbar/footer links) differ.
const REPO_URL = 'https://github.com/shijianjs/localai-cn-sources';

// GitHub Pages serves a project site from a sub-path (https://<owner>.github.io/<repo>),
// so `url`/`baseUrl` are injected by the workflow (see ../.github/workflows/DeployDocs.yml).
// The values below are local-development fallbacks.
const url = process.env.DOCS_URL ?? 'http://localhost:3000';
const baseUrl = process.env.DOCS_BASE_URL ?? '/localai-cn-sources/';

const config: Config = {
  title: 'localai-cn-sources',
  tagline: '让 LocalAI 在国内网络环境下可用',
  favicon: 'img/logo.svg',

  future: {
    v4: true,
  },

  url,
  baseUrl,

  onBrokenLinks: 'throw',

  // GitHub Pages serves `<path>/index.html` at `<path>/`, and 301-redirects `<path>` to `<path>/`.
  trailingSlash: true,

  // 站点只有中文版：内容直接写在 docs/ 下，不需要 i18n 目录。
  i18n: {
    defaultLocale: 'zh-Hans',
    locales: ['zh-Hans'],
    localeConfigs: {
      'zh-Hans': {label: '简体中文', direction: 'ltr', htmlLang: 'zh-Hans'},
    },
  },

  // The home page reads this from `siteConfig.customFields`.
  customFields: {
    repoUrl: REPO_URL,
    extensionVersion: EXTENSION_VERSION,
  },

  presets: [
    [
      'classic',
      {
        docs: {
          sidebarPath: './sidebars.ts',
          remarkPlugins: [
            [remarkVersionPlaceholder, {version: EXTENSION_VERSION, placeholder: '{{EXTENSION_VERSION}}'}],
            remarkMermaid,
          ],
          rehypePlugins: [rehypeColorSwatch],
          editUrl: `${REPO_URL}/tree/main/docs/`,
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      } satisfies Preset.Options,
    ],
  ],

  // Client-side enhancements from duckfn-docs-kit: `dfkExtensions` registers the
  // `dfk-*` home-page elements (no DuckDB wasm preload for this project), and
  // `dfkTocToggle` injects the TOC collapse control.
  plugins: [
    dfkExtensions({allowUnsignedExtensions: true, preload: []}),
    dfkTocToggle(),
  ],

  // Local search: lunr index generated at build time, no Algolia account.
  themes: [
    [
      '@easyops-cn/docusaurus-search-local',
      {
        language: ['zh'],
        highlightSearchTermsOnTargetPage: true,
        hashed: 'filename',
        indexBlog: false,
      },
    ],
  ],

  themeConfig: {
    docs: {
      sidebar: {
        hideable: true,
      },
    },
    image: 'img/logo.svg',
    colorMode: {
      respectPrefersColorScheme: true,
    },
    navbar: {
      hideOnScroll: true,
      title: 'localai-cn-sources',
      logo: {
        alt: 'localai-cn-sources logo',
        src: 'img/logo.svg',
      },
      items: [
        {
          type: 'docSidebar',
          sidebarId: 'userGuide',
          position: 'left',
          label: '用户指南',
        },
        {
          type: 'docSidebar',
          sidebarId: 'development',
          position: 'left',
          label: '开发指南',
        },
        {
          type: 'dropdown',
          label: '链接',
          position: 'right',
          items: [
            {label: 'GitHub', href: REPO_URL},
            {label: 'Releases', href: `${REPO_URL}/releases`},
            {label: 'localai-unlimited-svg', href: 'https://github.com/shijianjs/localai-unlimited-svg'},
            {label: 'LocalAI', href: 'https://github.com/mudler/LocalAI'},
          ],
        },
      ],
    },
    footer: {
      style: 'dark',
      links: [
        {
          title: '用户指南',
          items: [
            {label: '项目简介', to: '/docs/intro'},
            {label: '安装与切换', to: '/docs/user-guide/installation'},
            {label: '使用插件', to: '/docs/user-guide/using'},
          ],
        },
        {
          title: '开发指南',
          items: [
            {label: '快速开始', to: '/docs/development/quick-start'},
            {label: '架构与转换规则', to: '/docs/development/architecture'},
            {label: '构建与发版', to: '/docs/development/build-and-release'},
          ],
        },
        {
          title: '链接',
          items: [
            {label: 'GitHub', href: REPO_URL},
            {label: 'Releases', href: `${REPO_URL}/releases`},
            {label: 'LocalAI', href: 'https://github.com/mudler/LocalAI'},
          ],
        },
      ],
      copyright: `Copyright © ${new Date().getFullYear()} localai-cn-sources contributors. Built with Docusaurus.`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
      additionalLanguages: ['bash', 'yaml', 'json', 'python'],
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
