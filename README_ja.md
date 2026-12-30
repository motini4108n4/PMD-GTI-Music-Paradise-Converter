# PMD GTI-Music Paradise Converter V1.2.1

**V1.2.1:** FLACの標準DATEタグ（2012年）を追加し、従来のYEARは保持しました。他の形式や音声は変更していません。

非公式のローカル再生・変換用 Windows GUI ツールです。更新版（v1.2.1）です。

Windows ZIP を展開し、PMD_GTI-Music_Paradise_Converter.exe を起動してください。利用権限のある展開済み RomFS または sound/stream を選択します。ゲーム本体、音源、鍵、カバー画像は含みません。

- UI は日本語、英語、韓国語、簡体字中国語、繁体字中国語に対応します。曲名の6言語は独立して選択できます。
- 本編110曲を表示します。未使用曲「絶望のテーマ 2(未使用)」はオプションです。ダミー、SE、ME、DLC は対象外です。
- WAV、FLAC、MP3、ALAC、タグ、ユーザー指定カバー、ループ回数・目標分数・フェード、並列数、停止と既存出力保護に対応します。非ループ音声は後述の無音短縮条件に従います。
- 曲名対応表は自分が作成しました。個別の出典参照と照合状態は title_provenance.json に記録しています。曲名そのものの権利は各権利者に帰属します。

アプリソース、音声対応ソース、共通 Python 等の第三者ソースは別 ZIP です。再現手順は BUILD_AND_REPRODUCE.md、権利と依存関係は LICENSE_SCOPE.md と THIRD_PARTY.md、検証は VALIDATION.md を参照してください。

専用アイコン・カバー画像は同梱していません。利用権限のあるカバー画像をご自身で用意して選択してください。必要に応じて Microsoft の公式 Visual C++ x64 再頒布パッケージを使用してください。
https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist

非公式・非営利のファンツールです。同梱ライセンスと検証結果を参照してください。


### 非ループ曲の処理

非ループ曲にはフェードアウトを適用しません。曲の先頭または末尾に連続1秒以上の無音（PCM16で全チャンネルの振幅絶対値32以下、約-60.2 dBFS）がある場合に限り、0.5秒の無音を残して短縮します。全無音曲・曲中の無音・ループ曲は変更しません。

## V1.2 の変更点

他のツールと入出力、メタデータ、曲一覧、変換設定、ログの配置を統一しました。曲名・曲順・タグ・変換設定は従来どおりです。

## 高速化

v1.1では共通のネイティブDSP-ADPCMデコーダを採用し、従来のPython処理もフォールバックとして保持します。既定4並列、曲順・曲名・タグ・音質は変更ありません。詳細はVALIDATION.md、THIRD_PARTY.mdを参照してください。

ジャンルの初期値は、UI言語にかかわらずSoundtrackです。作曲者欄の日本語・英語プリセットは作品全体の音楽担当（[ノイジークローク](https://www.noisycroak.co.jp/works/product/pokedan_maguna.html)：いとうけいすけ,川越康弘／Keisuke Ito,Yasuhiro Kawagoe）を使用します。個々の曲の担当者を示すものではありません。任意の名前を入力するか、なしを選ぶこともできます。


[Build from source / 対応ソースとビルド手順](BUILD_FROM_REPOSITORY.md) · [v1.2.1 release](https://github.com/motini4108n4/PMD-GTI-Music-Paradise-Converter/releases/tag/v1.2.1)
