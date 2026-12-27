# PMD GTI-Music Paradise Converter

非公式のローカル再生・変換用 Windows GUI ツールです。初回公開版（v1.0）です。

Windows ZIP を展開し、PMD_GTI-Music_Paradise_Converter.exe を起動してください。利用権限のある展開済み RomFS または sound/stream を選択します。ゲーム本体、音源、鍵、カバー画像は含みません。

- UI は日本語、英語、韓国語、簡体字中国語、繁体字中国語に対応します。曲名の6言語は独立して選択できます。
- 本編110曲を表示します。未使用曲「絶望のテーマ 2(未使用)」はオプションです。ダミー、SE、ME、DLC は対象外です。
- WAV、FLAC、MP3、ALAC、タグ、ユーザー指定カバー、ループ回数・目標分数・フェード、並列数、停止と既存出力保護に対応します。非ループ音声は元の長さを保持します。
- 自作対応表の作成者はもちちです。個別の出典参照と照合状態は title_provenance.json に記録しています。曲名そのものの権利は各権利者に帰属します。

アプリソース、音声対応ソース、共通 Python 等の第三者ソースは別 ZIP です。再現手順は BUILD_AND_REPRODUCE.md、権利と依存関係は LICENSE_SCOPE.md と THIRD_PARTY.md、検証は audit/ を参照してください。

専用アイコン・カバー画像は同梱していません。利用権限のあるカバー画像をご自身で用意して選択してください。必要に応じて Microsoft の公式 Visual C++ x64 再頒布パッケージを使用してください。
https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist

非公式・非営利のファンツールです。同梱ライセンスと検証結果を参照してください。
