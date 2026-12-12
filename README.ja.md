# w3d-asset-pipeline — Web 3D 資産パイプラインツール群

[English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | 日本語

『Web 3D 資産エンジニアリング』連携ケースリポジトリ：アセットアラインメントチェック、圧縮パイプライン、レッドライン検査、デュアルエンジン品質ゲート台、
ビルドパイプラインの 5 点セットで、いずれも単独実行可能かつチーム CI に接続可能。本リポジトリは独立ケースリポジトリ（xr-code-suite 管理、
凍結タグ納品）であり、書籍章節とのバインディング関係は各コンポーネントに記載の章番号を参照。

## コンポーネント一覧

| コンポーネント | 章 | 職能 | 終了コード規約 |
| :--- | :--- | :--- | :--- |
| `check_alignment.py` | ch08 | 軸方向／単位／Pivot の 3 項目アラインメント照合 | 0=すべて一致（または `--check` 未使用）；1=1 項目でも不一致 |
| `compress-pipeline/` | ch09 | ベースライン生成 + 4 種類の圧縮 + 量子化統計 | 通常のビルドスクリプト、失敗時は非ゼロ |
| `asset-check/` | ch11 | 品質ゲート・レッドライン検査の項目別検証（面数／命名／テクスチャサイズ／マテリアル完全性） | 0=すべて合格；1=警告レベルのみ；2=1 項目でもブロックレベル |
| `quality-gate/` | ch27 | デュアルエンジン品質ゲート台：ルールエンジン + AI 補助チェック | 0=全合格；1=警告レベルのみ；2=1 項目でもブロックレベル |
| `build-pipeline/` | ch29 | 4 段オーケストレーション：コミット収集→品質ゲート→圧縮→検証統合 | 0=4 段すべて合格；1=警告レベルのみ；2=1 項目でもブロック |

## check_alignment.py — アラインメントチェックスクリプト（ch08）

`.glb` を 1 つ読み込み、軸方向・単位・Pivot の 3 項目を順に照合して結論を示す（第 8 章の対照表と同一口径）。サードパーティ依存ゼロ：GLB コンテナの JSON セグメントのみをパースし、POSITION アクセサの min/max 宣言からバウンディングボックスを推定するもので、バイナリセグメントは読まない。

```bash
python check_alignment.py <ファイル.glb>                     # 項目別照合レポートを出力
python check_alignment.py <ファイル.glb> --check             # 厳格モード：1 項目でも不一致なら終了コード 1
python check_alignment.py <ファイル.glb> --expect-height 2.45  # モデリング基準の総高さ（メートル）を指定、デフォルト 2.45
```

終了コード規約：`0` = 3 項目すべて一致（または `--check` 未使用）；`1` = 1 項目でも不一致。

## compress-pipeline — glTF 圧縮パイプライン（ch09）

ベースライン生成、Draco/KTX2/meshopt/組み合わせの 4 種類の圧縮と量子化統計、約 200 行規模の独立した再利用可能なスクリプト集。コマンド対照、KTX2 依存の説明、トレードオフマトリクスのデータ面は `compress-pipeline/README.md` を参照。

## asset-check — 自動チェックスクリプト（ch11）

glb アセットに対して品質ゲート・レッドライン検査の 4 次元（面数／命名／テクスチャサイズ／マテリアル完全性）を項目別に検証し、項目別
判定 + サマリー付きのチェックレポート（可読テキスト + `--report` 構造化 JSON）を出力する。しきい値はスクリプト
上部の設定セクションに集約されており、コマンドライン引数で一時的に上書き可能。サードパーティ依存ゼロ：GLB コンテナの JSON セグメント
とテクスチャヘッダーフィールド（PNG/JPEG）のみをパースし、面数はアクセサ宣言のカウントを使用、ジオメトリバイナリは展開しない。

```bash
python asset-check/asset_check.py <ファイル.glb | ディレクトリ>        # 項目別判定 + サマリー
python asset-check/asset_check.py <ディレクトリ> --report 报告.json # 構造化チェックレポートを別名保存
python asset-check/asset_check.py <ディレクトリ> --tri-warn 30000 --tri-block 50000 --tex-side 2048
```

終了コード規約（CI 組み込み時のインターフェース位置）：`0` = すべて合格（適合）；`1` = 警告レベルのみ発火
（リポジトリ登録は可能だが要改善）；`2` = 1 項目でもブロックレベル発火（リポジトリ登録不可）。CI への接続は終了コードのみで判定可能。

> レッドライン値について：面数の 2 線（警告／ブロック）、テクスチャ 1 辺上限の現在値は第 11 章
> checklist の確定に伴って定まる；チーム口径変更時はスクリプト上部のしきい値設定セクション 1 箇所のみ修正すればよい。

## quality-gate — デュアルエンジン品質ゲート台（ch27）

ルールエンジン（`checks.json` 設定面駆動）と AI 補助チェックのデュアルエンジンにより、可読レポート + 構造化
JSON レシートを生成する。コンポーネント構造、チェック項目の設定と拡張方法は `quality-gate/README.md` を参照。

## build-pipeline — アセットビルドパイプライン（ch29）

4 段オーケストレーション（コミット収集→品質ゲート→圧縮→検証統合）、コンポーネント無改写配線：品質ゲート段は `asset-check`
と `quality-gate` を呼び出し、圧縮段は `compress-pipeline` を呼び出し、それぞれ 1 コマンド実行・1 終了コード返却。
自己テストと演習の記録は `build-pipeline/records/`、コンポーネント説明は `build-pipeline/README.md` を参照。

## 関連書籍および章節マッピング

> 同一ケースリポジトリに今後他の書籍を接続する場合は、この節の下に書籍サブセクションを追加する。

### 書一『Web 3D 資産エンジニアリング：Three.js × Blender 全チェーンパイプライン』（巻二〜巻五）

- 原稿の位置づけ：xr-know-023、第 8・9・11・27・29 章本文コードブロックに本リポジトリの `source=` アンカーを紐付け
- 対応バージョン：`v0.1.0-20261210`（registry 凍結タグ、コードはこれを基準とする）

| 章 | 章題 | 対応ソースファイル |
| :--- | :--- | :--- |
| 8 | 座標系と単位アラインメント | `check_alignment.py` |
| 9 | glTF 規格と圧縮 | `compress-pipeline/make-baseline.mjs` + `compress-pipeline/compress.mjs` + `compress-pipeline/stats.mjs` |
| 11 | アセット検体と品質ゲート・レッドライン | `asset-check/asset_check.py` |
| 27 | ケース三 AI アセット品質ゲートパイプライン | `quality-gate/qg/rules.py` + `quality-gate/qg/ai_assist.py` + `quality-gate/qg/pipeline.py` + `quality-gate/qg/report.py` + `quality-gate/selftest.py` |
| 29 | 自動化ビルドとリリース納品 | `build-pipeline/build_pipeline.py` + `build-pipeline/version_registry.py` + `build-pipeline/fallback_gate.py` + `build-pipeline/test/selftest.py` |
