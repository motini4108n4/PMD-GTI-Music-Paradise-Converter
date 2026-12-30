"""Translations for runtime messages. Paths and diagnostic details remain intact."""
TEXT = {
    "待機中 (idle)": ("Idle", "대기 중", "空闲", "待機中"),
    "処理中 ": ("Processing ", "처리 중 ", "正在处理 ", "處理中 "),
    "エラー (Error)": ("Error", "오류", "错误", "錯誤"),
    "出力先": ("Output location", "출력 위치", "输出位置", "輸出位置"),
    "出力先は入力フォルダの外に指定してください": ("Choose an output location outside the input folder.", "입력 폴더 외부에 출력 위치를 지정하세요.", "请将输出位置设在输入文件夹之外。", "請將輸出位置設在輸入資料夾之外。"),
    "入力フォルダが見つかりません: ": ("Input folder not found: ", "입력 폴더를 찾을 수 없습니다: ", "找不到输入文件夹：", "找不到輸入資料夾："),
    "入力フォルダが空です / 曲の選択": ("No input / track selection", "입력 없음 / 곡 선택", "无输入 / 曲目选择", "無輸入 / 曲目選擇"),
    "入力フォルダに .bcstm ファイルが見つからないか、曲の選択がチェックされていません。": ("No BCSTM files were found or no tracks were selected.", "BCSTM 파일이 없거나 선택한 곡이 없습니다.", "未找到 BCSTM 文件或未选择曲目。", "找不到 BCSTM 檔案或未選擇曲目。"),
    "曲の選択 (Track selection) で変換したい曲にチェックしてください。": ("Select tracks to convert in Track selection.", "곡 선택에서 변환할 곡을 선택하세요.", "请在曲目选择中勾选要转换的曲目。", "請在曲目選擇中勾選要轉換的曲目。"),
    "並列数は1〜8 workerで指定してください": ("Choose 1–8 workers.", "병렬 작업 수를 1~8로 지정하세요.", "请选择 1–8 个并行任务。", "請選擇 1–8 個平行工作。"),
    "ffmpeg.exe が見つかりません": ("ffmpeg.exe was not found.", "ffmpeg.exe를 찾을 수 없습니다.", "找不到 ffmpeg.exe。", "找不到 ffmpeg.exe。"),
    "目標時間は0〜240分の数値で指定してください": ("Enter a target between 0 and 240 minutes.", "목표 시간을 0~240분으로 입력하세요.", "请输入 0–240 分钟的目标时间。", "請輸入 0–240 分鐘的目標時間。"),
    "目標時間は0〜240分の有限値で指定してください": ("Enter a finite target between 0 and 240 minutes.", "목표 시간을 0~240분의 유한한 값으로 입력하세요.", "请输入 0–240 分钟的有限值。", "請輸入 0–240 分鐘的有限值。"),
    "ジャケット画像 (Artwork)": ("Artwork", "커버 이미지", "封面图片", "封面圖片"),
    "選択中の画像が見つかりません。": ("The selected image was not found.", "선택한 이미지를 찾을 수 없습니다.", "找不到所选图片。", "找不到所選圖片。"),
    "画像を読みできませんでした:": ("Could not read the image:", "이미지를 읽을 수 없습니다:", "无法读取图片：", "無法讀取圖片："),
    "プレビュー (Preview)": ("Preview", "미리 보기", "预览", "預覽"),
    "曲名ファイル": ("Title catalog", "곡명 목록", "曲名目录", "曲名目錄"),
    "曲名ファイルに規則が見つかりませんでした": ("No title rules were found.", "곡명 규칙이 없습니다.", "未找到曲名规则。", "找不到曲名規則。"),
    "停止を要求しました…": ("Stop requested…", "중지를 요청했습니다…", "已请求停止…", "已要求停止…"),
    "入力フォルダ: ": ("Input folder: ", "입력 폴더: ", "输入文件夹：", "輸入資料夾："),
    "出力フォルダ: ": ("Output folder: ", "출력 폴더: ", "输出文件夹：", "輸出資料夾："),
    "検出: ": ("Detected: ", "감지: ", "检测到：", "偵測到："),
    "曲リストを更新しました: ": ("Track list refreshed: ", "곡 목록을 새로 고쳤습니다: ", "曲目列表已刷新：", "曲目清單已更新："),
    "ジャケット画像を更新しました: ": ("Artwork list refreshed: ", "커버 목록을 새로 고쳤습니다: ", "封面列表已刷新：", "封面清單已更新："),
    "設定の保存に失敗しました: ": ("Could not save settings: ", "설정 저장 실패: ", "无法保存设置：", "無法儲存設定："),
    "致命的エラー (FATAL): ": ("Fatal error: ", "치명적 오류: ", "严重错误：", "嚴重錯誤："),
    "[成功] ": ("[OK] ", "[성공] ", "[成功] ", "[成功] "),
    "[失敗] ": ("[Failed] ", "[실패] ", "[失败] ", "[失敗] "),
    "[スキップ] ": ("[Skipped] ", "[건너뜀] ", "[跳过] ", "[略過] "),
    "[警告] ": ("[Warning] ", "[경고] ", "[警告] ", "[警告] "),
    "[情報] ": ("[Info] ", "[정보] ", "[信息] ", "[資訊] "),
    "── 結果サマリー ──": ("── Results ──", "── 결과 ──", "── 结果 ──", "── 結果 ──"),
    "ユーザーによって停止されました": ("Stopped by user", "사용자가 중지했습니다", "用户已停止", "使用者已停止"),
}
CODES = ("en", "ko", "zh-CN", "zh-TW")


def translate(text, code):
    if code not in CODES or not isinstance(text, str):
        return text
    index = CODES.index(code)
    for source in sorted(TEXT, key=len, reverse=True):
        if text.startswith(source):
            return TEXT[source][index] + text[len(source):]
    # A worker message may be prefixed with the source filename.
    if text.startswith("[") and "] " in text:
        prefix, rest = text.split("] ", 1)
        return prefix + "] " + translate(rest, code)
    return text
