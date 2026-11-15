# Passato インストールガイド（Windows）

スタジオのパソコンに入れる手順です。インストーラーはありません。**コピーして展開するだけ**で、パソコンの設定は変えません。

## 1. 用意するもの
- `Passato-windows.zip` と `Passato-windows.zip.sha256`（USBメモリで受け取ります）
- Windows 10 / 11（64ビット）。4K素材を検査する場合は、メモリ8GB以上をおすすめします。

## 2. コピーして展開する
- USBから、パソコンの**内蔵ドライブ**（例：`C:\Passato`）へzipをコピーします。USBやネットワークドライブの上では実行しないでください。
- zipを右クリックして「すべて展開」。展開先は短いパスにしてください（例：`C:\Passato`）。

## 3. （任意）ファイルが正しいか確認する
PowerShellで次を実行し、表示されたハッシュが `.sha256` ファイルの文字列と同じか確かめます。

`Get-FileHash C:\Passato\Passato-windows.zip -Algorithm SHA256`

## 4. 起動する
- `Passato\Passato.exe` をダブルクリックします。黒い画面が開き、ブラウザでPassatoが表示されます。**黒い画面は閉じないでください**（閉じると終了します）。
- 通信はこのパソコンの中だけです。

## 5. 納品データを検査する（1コマンド）
PowerShellで、納品フォルダと出力先を指定します。

`C:\Passato\Passato\Passato.exe run "D:\納品\C012" --out "D:\検査結果\C012"`

- 形式は自動で判定します：TGA連番、PNG / TIFF連番、PSD（`studio_profile.json` と `palette.json` が必要）、TLV、Passatoのカットフォルダ。
- 出力先に、`report.html`（日本語のレポート。ブラウザで開く）と、リテイク表（`retake_list_ja.xlsx` と `.html`）ができます。
- 出力先は**新しいフォルダ**にしてください。納品データは書き換えません。

## 6. Windowsに警告が出たとき
Passato.exe にはまだコード署名がないため、次のような表示が出ることがあります。

- **「Windows によって PC が保護されました」**：「詳細情報」→「実行」を押します。USBからコピーした場合は、通常は出ません。ダウンロードしたzipの場合は、展開する前にzipを右クリック →「プロパティ」→「許可する」にチェック →「OK」。
- **会社の設定で実行できない / ウイルス対策ソフトに止められた**：IT担当者に、`Passato-windows.zip.sha256` のハッシュ（SHA-256）で許可リストへの登録（または例外登録）を依頼してください。署名のない実行ファイルは、誤って検知されることがあります。
- **ファイアウォールの確認が出た**：許可しなくても動きます（Passatoはこのパソコンの中だけで動きます）。

## 7. ライセンスファイルがある場合
`%APPDATA%\Passato\licence.json` に置きます（エクスプローラーのアドレス欄に `%APPDATA%\Passato` と入力すると開きます）。

## 8. うまく動かないとき
`C:\Passato\Passato\Passato.exe support-bundle --out C:\Passato\support.zip` で、ログと設定だけのzipを作れます（画像やスタジオのファイルは含みません）。送るかどうかはご自身で決められ、送る前にzipの中身を確認できます。Passatoが自動で送ることはありません。

## 9. 削除する
展開したフォルダを削除します。設定は `%APPDATA%\Passato`、ログは `%LOCALAPPDATA%\Passato\Logs` にあります（不要なら削除してください）。
