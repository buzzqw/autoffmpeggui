# -*- coding: utf-8 -*-
"""Runtime English/Italian UI catalogue and helpers.

The interface is authored with a mix of English labels and technical terms.
Instead of requiring every widget to be wrapped in ``self.tr()``, Qt widgets
are retranslated at runtime from this single catalogue whenever the language
preference changes.  Combination-box item texts that are used as internal
values (encoding modes, containers, presets, ...) are intentionally left
untouched; they carry ``itemData`` values and keep their technical names.
"""

from PyQt6.QtCore import QLocale

SUPPORTED_LANGUAGES = ("en", "it")
LANGUAGE_LABELS = (("system", "Sistema"), ("en", "English"), ("it", "Italiano"))

# Canonical English label -> Italian translation.
EN_IT = {
    # Menu / actions
    "&File": "&File",
    "Open": "Apri",
    "Open...": "Apri...",
    "Add folder": "Aggiungi cartella",
    "Recent files": "File recenti",
    "Quit": "Esci",
    "&Edit": "&Modifica",
    "Reset command": "Ripristina comando",
    "Clear log": "Pulisci log",
    "&View": "&Visualizza",
    "Toggle theme": "Cambia tema",
    "Follow system theme": "Segui tema di sistema",
    "Advanced options": "Opzioni avanzate",
    "Hide advanced options": "Nascondi opzioni avanzate",
    "Toggle command panel": "Mostra/nascondi comando",
    "Language": "Lingua",
    "System": "Sistema",
    "&Tools": "S&trumenti",
    "Quick wizard": "Procedura guidata",
    "Calculate bitrate": "Calcola bitrate",
    "&Help": "&Aiuto",
    "Manual": "Manuale",
    "About": "Informazioni",
    "Save queue": "Salva coda",
    "Load queue": "Carica coda",
    "Export log": "Esporta log",
    "Theme": "Tema",
    "Dark": "Scuro",
    "Light": "Chiaro",
    "Delete": "Elimina",
    "Duplicate": "Duplica",
    "Inspect command": "Ispeziona comando",
    "Retry failed": "Riprova falliti",
    "Remove completed": "Rimuovi completati",
    "Move up": "Sposta su",
    "Move down": "Sposta giù",

    # Top source / encoding groups
    "Source File": "File sorgente",
    "Source file": "File sorgente",
    "Input:": "Input:",
    "Browse...": "Sfoglia...",
    "Blu-ray...": "Blu-ray...",
    "Play": "Riproduci",
    "Preview": "Anteprima",
    "Shots": "Anteprime",
    "Output name:": "Nome output:",
    "Drag & drop a file or folder here": "Trascina qui un file o una cartella",
    "Rilascia qui i file o le cartelle": "Rilascia qui i file o le cartelle",
    "Output effettivo: (non impostato)": "Output effettivo: (non impostato)",
    "Encoding": "Codifica",
    "Ready": "Pronto",
    "Apri output": "Apri output",
    "Cancel": "Annulla",
    "Encode": "Codifica",
    "Add to Queue": "Aggiungi alla coda",
    "Start Queue": "Avvia coda",
    "Generated command": "Comando generato",
    "Nascondi comando": "Nascondi comando",
    "Mostra comando": "Mostra comando",
    "Preview command": "Anteprima comando",
    "Run edited command": "Esegui comando modificato",

    # Tabs
    "Video": "Video",
    "AviSynth+": "AviSynth+",
    "Blu-ray": "Blu-ray",
    "Tracks": "Tracce",
    "Info": "Info",
    "Queue": "Coda",
    "FFmpeg": "FFmpeg",
    "Profiles": "Profili",
    "Encoder options": "Opzioni encoder",
    "Tools - Muxing": "Strumenti - Muxing",
    "Log": "Log",
    "Manual": "Manuale",

    # Sidebar
    "1 Source": "1 Sorgente",
    "2 Video": "2 Video",
    "3 Tracks": "3 Tracce",
    "4 Output/Queue": "4 Output/Coda",
    "5 Tools": "5 Strumenti",
    "6 Log": "6 Log",
    "Advanced": "Avanzate",
    "Navigazione rapida tra le sezioni": "Navigazione rapida tra le sezioni",
    "Navigazione sezioni": "Navigazione sezioni",

    # Video tab
    "Device profile:": "Profilo dispositivo:",
    "Process with:": "Elabora con:",
    "Video encoder:": "Encoder video:",
    "Preset:": "Preset:",
    "Mode:": "Modalità:",
    "HW accel:": "Accel. HW:",
    "HW decode:": "Decodifica HW:",
    "Quality:": "Qualità:",
    "Bitrate:": "Bitrate:",
    "kbit/s": "kbit/s",
    "Target MB:": "Target MB:",
    "Calculate": "Calcola",
    "FPS:": "FPS:",
    "Frames:": "Fotogrammi:",
    "Trim:": "Taglio:",
    "Deinterlace": "Deinterlaccia",
    "Deinterlace (yadif)": "Deinterlaccia (yadif)",
    "Deinterlace (bwdif)": "Deinterlaccia (bwdif)",
    "Chapters": "Capitoli",
    "Keep chapters": "Mantieni capitoli",
    "Metadata": "Metadati",
    "Keep metadata": "Mantieni metadati",
    "Separate streams": "Stream separati",
    "Export separate streams (no mux)": "Esporta stream separati (senza mux)",
    "Keep generated files": "Mantieni file generati",
    "Keep generated stream files": "Mantieni i file generati",
    "Si": "Sì",
    "No file loaded": "Nessun file caricato",
    "Video encoding": "Codifica video",
    "Filtri": "Filtri",
    "Denoise:": "Riduci rumore:",
    "LUT:": "LUT:",
    "Deband (gradienti)": "Deband (gradienti)",
    "Deband": "Deband",
    "Ridimensiona / ritaglia": "Ridimensiona / ritaglia",
    "Resize / crop": "Ridimensiona / ritaglia",
    "Resize / crop": "Ridimensiona / ritaglia",
    "Allow resize / crop": "Consenti resize / crop",
    "Size:": "Dimensioni:",
    "MOD:": "MOD:",
    "Size %:": "Dim. %:",
    "Auto crop": "Auto crop",
    "Crop:": "Ritaglio:",
    "DAR:": "DAR:",
    "HDR / Color": "HDR / Colore",
    "HDR10+ file:": "File HDR10+:",
    "Master display:": "Master display:",
    "MaxCLL/FALL:": "MaxCLL/FALL:",
    "Qualità / analisi": "Qualità / analisi",
    "Metrica:": "Metrica:",
    "Misura dopo la codifica": "Misura dopo la codifica",
    "Misura qualità": "Misura qualità",
    "Misura qualità output": "Misura qualità output",
    "CRF adattiva (target VMAF)": "CRF adattiva (target VMAF)",
    "Target VMAF:": "Target VMAF:",
    "Calcola CRF": "Calcola CRF",
    "Calcola CRF adattiva": "Calcola CRF adattiva",
    "Gain:": "Guadagno:",
    "Normalize loudness (loudnorm)": "Normalizza loudness (loudnorm)",
    "Loudnorm I:": "Loudnorm I:",
    "TP:": "TP:",
    "LRA:": "LRA:",
    "Audio:": "Audio:",
    "Subs:": "Sottotitoli:",
    "Source filter:": "Filtro sorgente:",
    "Filter ownership:": "Gestione filtri:",
    "External script:": "Script esterno:",
    "Plugin paths:": "Percorsi plugin:",
    "Insert filter:": "Inserisci filtro:",
    "Insert": "Inserisci",
    "Generate template": "Genera template",
    "Load script": "Carica script",
    "Save script": "Salva script",
    "Validate": "Valida",
    "AviSynth source": "Sorgente AviSynth",
    "Enable AviSynth+ processing": "Abilita elaborazione AviSynth+",
    "Disabled": "Disabilitato",
    "Enabled": "Abilitato",
    "Template ready": "Template pronto",
    "Filter inserted": "Filtro inserito",
    "Script is empty": "Lo script è vuoto",
    "Script path does not exist": "Il percorso dello script non esiste",
    "Syntax is evaluated by AviSynth/FFmpeg at preview or encode time":
        "La sintassi viene valutata da AviSynth/FFmpeg in anteprima o codifica",

    # Tracks / queue / tools / profiles / log tabs
    "Audio tracks": "Tracce audio",
    "Subtitle tracks": "Tracce sottotitoli",
    "Include this audio track": "Includi questa traccia audio",
    "Include this subtitle track": "Includi questa traccia sottotitoli",
    "Include this track": "Includi questa traccia",
    "Burn": "Incorpora",
    "lang": "lingua",
    "Codec audio": "Codec audio",
    "Bitrate audio": "Bitrate audio",
    "Canali audio": "Canali audio",
    "Campionamento audio": "Campionamento audio",
    "Encoder audio": "Encoder audio",
    "Argomenti encoder audio": "Argomenti encoder audio",
    "extra args": "argomenti extra",
    "Coda dei job": "Coda dei job",
    "Coda vuota": "Coda vuota",
    "Save queue": "Salva coda",
    "Load queue": "Carica coda",
    "Coda job: stato, durata, output. Trascina per riordinare.":
        "Coda job: stato, durata, output. Trascina per riordinare.",
    "Retry failed": "Riprova falliti",
    "Remove completed": "Rimuovi completati",
    "Remove selected": "Rimuovi selezionati",
    "Remove all tracks": "Rimuovi tutte le tracce",
    "Clear overrides": "Pulisci override",
    "Profile family:": "Famiglia profilo:",
    "Profile default": "Default profilo",
    "Reload from disk": "Ricarica dal disco",
    "Save & reload": "Salva e ricarica",
    "Load catalog": "Carica catalogo",
    "FFmpeg encoder options without the leading dash":
        "Opzioni encoder FFmpeg senza il trattino iniziale",
    "Partially checked = profile/FFmpeg default":
        "Parzialmente spuntato = default profilo/FFmpeg",
    "Selected automatically from the active video profile":
        "Selezionato automaticamente dal profilo video attivo",
    "External-encoder option; disabled for FFmpeg":
        "Opzione encoder esterno; disabilitata per FFmpeg",
    "Replace this name with any FFmpeg option":
        "Sostituisci questo nome con qualsiasi opzione FFmpeg",
    "value": "valore",
    "Generated mux command:": "Comando mux generato:",
    "Mux with mkvmerge": "Mux con mkvmerge",
    "Mux with mkvmerge (MKVToolNix), best delay support":
        "Mux con mkvmerge (MKVToolNix), miglior supporto ritardi",
    "Mux with ffmpeg": "Mux con ffmpeg",
    "Mux with ffmpeg stream copy": "Mux con ffmpeg stream copy",
    "Use and analyze": "Usa e analizza",
    "Scan playlists": "Scansiona playlist",
    "Output MKV file path": "Percorso file MKV di output",
    "Choose the output MKV file": "Scegli il file MKV di output",
    "Muxing...": "Muxing...",
    "Filtro log": "Filtro log",
    "Cerca nel log...": "Cerca nel log...",
    "Filtra le righe visualizzate nel log":
        "Filtra le righe visualizzate nel log",
    "Pulisci log": "Pulisci log",
    "Esporta log": "Esporta log",
    "Salva il log corrente in un file": "Salva il log corrente in un file",
    "Static binaries": "Binari statici",
    "Download static FFmpeg": "Scarica FFmpeg statico",
    "Download dovi_tool": "Scarica dovi_tool",
    "Open applications folder": "Apri cartella applicazioni",
    "Cancel download": "Annulla download",
    "Download in corso...": "Download in corso...",
    "Starting download...": "Avvio download...",
    "Scarica i binari statici o installa FFmpeg nel sistema.":
        "Scarica i binari statici o installa FFmpeg nel sistema.",
    "No hardware encoder detected in this ffmpeg build":
        "Nessun encoder hardware rilevato in questa build di ffmpeg",
    "mkvmerge (MKVToolNix) not found in PATH":
        "mkvmerge (MKVToolNix) non trovato in PATH",
    "No black borders found": "Nessun bordo nero rilevato",
    "No mux: video/audio/subs written as separate files":
        "Nessun mux: video/audio/sottotitoli scritti in file separati",
    "One file per stream is written next to the input":
        "Viene scritto un file per stream accanto all'input",
    "Apri FFmpeg / Scarica": "Apri FFmpeg / Scarica",
    "Apri Log": "Apri Log",
    "Riprendi job interrotti": "Riprendi job interrotti",
    "Riprende i job interrotti o non completati dalla coda":
        "Riprende i job interrotti o non completati dalla coda",
    "Analisi cartella fallita": "Analisi cartella fallita",
    "Analisi fallita": "Analisi fallita",
    "Analisi sorgente...": "Analisi sorgente...",
    "Calcolo bitrate...": "Calcolo bitrate...",
    "Avvio codifica...": "Avvio codifica...",
    "Annullamento in corso...": "Annullamento in corso...",
    "Annullamento download...": "Annullamento download...",
    "Annulla il download in corso": "Annulla il download in corso",

    # Dialogs and messages
    "Annullare la codifica in corso?": "Annullare la codifica in corso?",
    "Una codifica è in corso. Uscire e annullarla?":
        "Una codifica è in corso. Uscire e annullarla?",
    "Spegnere il computer al termine?": "Spegnere il computer al termine?",
    "Spegnimento tra 60 secondi. Premi Annulla per annullare.":
        "Spegnimento tra 60 secondi. Premi Annulla per annullare.",
    "Riprendere i job interrotti nella coda?":
        "Riprendere i job interrotti nella coda?",
    "La coda contiene già dei job. Vuoi aggiungerli o sostituirli?":
        "La coda contiene già dei job. Vuoi aggiungerli o sostituirli?",
    "Aggiungi": "Aggiungi",
    "Sostituisci": "Sostituisci",
    "Annulla": "Annulla",

    # Tooltips and descriptions
    "Select the input media file (Ctrl+O)":
        "Seleziona il file multimediale di input (Ctrl+O)",
    "Open a media file (Ctrl+O)": "Apri un file multimediale (Ctrl+O)",
    "Select the input media file": "Seleziona il file multimediale di input",
    "Source media file to convert": "File multimediale sorgente da convertire",
    "Add every media file in a folder to the queue":
        "Aggiungi tutti i file multimediali di una cartella alla coda",
    "Open a Blu-ray ISO or BDMV folder": "Apri un ISO Blu-ray o cartella BDMV",
    "Show Blu-ray, profiles, FFmpeg and log tabs":
        "Mostra le tab Blu-ray, Profili, FFmpeg e Log",
    "Play the input file with ffplay":
        "Riproduci il file di input con ffplay",
    "Preview with resize/crop/deinterlace filters applied":
        "Anteprima con filtri ridimensiona/ritaglia/deinterlaccia applicati",
    "Extract preview thumbnails with ffmpeg":
        "Estrai anteprime con ffmpeg",
    "Guided setup for a complete encode job (Ctrl+W)":
        "Procedura guidata per un job di codifica completo (Ctrl+W)",
    "Choose the output base name": "Scegli il nome base dell'output",
    "Final output path that will be used for encoding":
        "Percorso finale dell'output usato per la codifica",
    "Final output path without extension; choose the container next":
        "Percorso output senza estensione; scegli poi il container",
    "Output container: MP4/MKV/MOV/AVI/WebM/MPEG-TS. MKV uses mkvmerge when available":
        "Container output: MP4/MKV/MOV/AVI/WebM/MPEG-TS. MKV usa mkvmerge se disponibile",
    "Start encoding the current file (Ctrl+E)":
        "Avvia la codifica del file corrente (Ctrl+E)",
    "Add the current job to the queue without starting it":
        "Aggiungi il job corrente alla coda senza avviarlo",
    "Start all the queued jobs": "Avvia tutti i job in coda",
    "Cancel the running jobs (Esc)": "Annulla i job in esecuzione (Esc)",
    "Action to run when the queue finishes":
        "Azione da eseguire al termine della coda",
    "Open the folder of the last completed output":
        "Apri la cartella dell'ultimo output completato",
    "Collapse or expand the command panel":
        "Comprimi o espandi il pannello comando",
    "Regenerate the command preview now":
        "Rigenera ora l'anteprima del comando",
    "Run the command exactly as edited above":
        "Esegui il comando esattamente come modificato sopra",
    "The generated ffmpeg command. It updates automatically as you change options; you can edit it and run it directly.":
        "Comando ffmpeg generato. Si aggiorna automaticamente cambiando le opzioni; puoi modificarlo ed eseguirlo direttamente.",
    "Show the Log tab and the last error lines":
        "Mostra la tab Log e le ultime righe di errore",
    "Regenerate the command from the current options (Ctrl+R)":
        "Rigenera il comando dalle opzioni correnti (Ctrl+R)",
    "Open the Quick wizard (Ctrl+W)": "Apri la procedura guidata (Ctrl+W)",
    "Open the manual (F1)": "Apri il manuale (F1)",
    "Close AutoFFmpegGui (Ctrl+Q)": "Chiudi AutoFFmpegGui (Ctrl+Q)",
    "Support AutoFFmpegGui with PayPal": "Supporta AutoFFmpegGui con PayPal",
    "Donate with PayPal": "Dona con PayPal",
    "Cambia tema: Scuro / Chiaro / Segui sistema":
        "Cambia tema: Scuro / Chiaro / Segui sistema",
    "Choose the video processing engine. AviSynth+ enables the AviSynth+ tab with its script editor and filters.":
        "Scegli il motore di elaborazione video. AviSynth+ abilita la tab AviSynth+ con editor di script e filtri.",
    "Explicitly select an external encoder. FFmpeg/AviSynth decode the video and pipe Y4M frames to the selected CLI encoder.":
        "Seleziona esplicitamente un encoder esterno. FFmpeg/AviSynth decodifica il video e invia frame Y4M all'encoder CLI scelto.",
    "Quality (CRF) targets a visual quality, bitrate modes target a size, and copy/remux/audio-only avoid re-encoding":
        "Quality (CRF) punta alla qualità visiva, le modalità bitrate alla dimensione; copy/remux/solo audio evitano la ricodifica",
    "Hardware accelerated encoders actually present in your ffmpeg build":
        "Encoder accelerati via hardware realmente presenti nella tua build ffmpeg",
    "Decodifica hardware opzionale; può richiedere driver/GPU compatibili; non usata per audio-only/remux":
        "Decodifica hardware opzionale; può richiedere driver/GPU compatibili; non usata per audio-only/remux",
    "Target video bitrate in kbit/s": "Bitrate video target in kbit/s",
    "Desired total file size in MB":
        "Dimensione totale file desiderata in MB",
    "Compute the video bitrate from the target size and audio bitrates":
        "Calcola il bitrate video dalla dimensione target e dai bitrate audio",
    "Output frame rate (\"automatic\" keeps the source rate)":
        "Frame rate di output (\"automatic\" mantiene quello sorgente)",
    "Maximum number of frames to encode (empty = all frames)":
        "Numero massimo di fotogrammi da codificare (vuoto = tutti)",
    "Start time (HH:MM:SS or seconds)":
        "Tempo iniziale (HH:MM:SS o secondi)",
    "End time (HH:MM:SS or seconds)":
        "Tempo finale (HH:MM:SS o secondi)",
    "start (HH:MM:SS)": "inizio (HH:MM:SS)",
    "end (HH:MM:SS)": "fine (HH:MM:SS)",
    "Deinterlace interlaced video (yadif)":
        "Deinterlaccia video interlacciato (yadif)",
    "Copy the chapters from the source":
        "Copia i capitoli dalla sorgente",
    "Copy the global metadata from the source":
        "Copia i metadati globali dalla sorgente",
    "Write each stream (video, per-track audio, per-track subtitle) to its own file instead of muxing them into one container":
        "Scrive ogni stream (video, audio e sottotitoli per traccia) in un file separato invece di muxarli in un container",
    "Keep generated video, audio, subtitle and intermediate files in a folder named after the input file":
        "Mantiene i file video, audio, sottotitoli e intermedi generati in una cartella col nome del file di input",
    "Riduzione rumore video (denoise) applicata prima della codifica":
        "Riduzione rumore video (denoise) applicata prima della codifica",
    "Riduce il banding nei gradienti (filtro deband)":
        "Riduce il banding nei gradienti (filtro deband)",
    "File LUT 3D opzionale (.cube/.3dl) applicato con lut3d":
        "File LUT 3D opzionale (.cube/.3dl) applicato con lut3d",
    "Scegli un file LUT (.cube/.3dl)": "Scegli un file LUT (.cube/.3dl)",
    "Enable resize and crop of the video":
        "Abilita ridimensionamento e ritaglio del video",
    "Target width in pixels": "Larghezza target in pixel",
    "Target height in pixels": "Altezza target in pixel",
    "Dimension modulus used to round the size":
        "Modulo dimensioni usato per arrotondare la dimensione",
    "Resize percentage (100% = original size)":
        "Percentuale di ridimensionamento (100% = dimensione originale)",
    "Detect black borders with ffmpeg cropdetect":
        "Rileva bordi neri con ffmpeg cropdetect",
    "Crop pixels from the left": "Ritaglia pixel da sinistra",
    "Crop pixels from the right": "Ritaglia pixel da destra",
    "Crop pixels from the top": "Ritaglia pixel dall'alto",
    "Crop pixels from the bottom": "Ritaglia pixel dal basso",
    "Display aspect ratio of the output size":
        "Aspect ratio di visualizzazione della dimensione output",
    "HDR10 / HLG: 10-bit BT.2020 with PQ/HLG.\nHDR10+: needs a JSON metadata file.\nDolby Vision: re-encodes using the source DV RPU (dovi_tool).":
        "HDR10 / HLG: 10-bit BT.2020 con PQ/HLG.\nHDR10+: richiede un file JSON di metadati.\nDolby Vision: ricodifica usando l'RPU DV sorgente (dovi_tool).",
    "HDR10+ JSON metadata file": "File metadati JSON HDR10+",
    "Browse for the HDR10+ JSON file": "Sfoglia il file JSON HDR10+",
    "Sfoglia metadati HDR10+": "Sfoglia metadati HDR10+",
    "x265 master-display metadata (BT.2020/P3)":
        "Metadati master-display x265 (BT.2020/P3)",
    "MaxCLL,MaxFALL in nits, e.g. 1000,400":
        "MaxCLL,MaxFALL in nits, es. 1000,400",
    "Metrica di qualità oggettiva per confrontare output e sorgente (SSIM, PSNR o VMAF)":
        "Metrica di qualità oggettiva per confrontare output e sorgente (SSIM, PSNR o VMAF)",
    "Metrica per Misura qualità e Misura dopo la codifica (SSIM, PSNR o VMAF). La CRF adattiva usa sempre VMAF.":
        "Metrica per Misura qualità e Misura dopo la codifica (SSIM, PSNR o VMAF). La CRF adattiva usa sempre VMAF.",
    "Esegue automaticamente la misura di qualità al termine dell'encode":
        "Esegue automaticamente la misura di qualità al termine dell'encode",
    "Misura SSIM/PSNR/VMAF tra sorgente e output corrente":
        "Misura SSIM/PSNR/VMAF tra sorgente e output corrente",
    "Risultato dell'ultima misura di qualità":
        "Risultato dell'ultima misura di qualità",
    "Abilita la ricerca automatica del CRF che raggiunge il target VMAF richiesto":
        "Abilita la ricerca automatica del CRF che raggiunge il target VMAF richiesto",
    "Valore VMAF target per la ricerca CRF adattiva (50-100)":
        "Valore VMAF target per la ricerca CRF adattiva (50-100)",
    "Esegue un breve campione e cerca il CRF che raggiunge il target VMAF":
        "Esegue un breve campione e cerca il CRF che raggiunge il target VMAF",
    "Normalize loudness with a two-pass loudnorm filter":
        "Normalizza la loudness con filtro loudnorm a due passaggi",
    "Volume adjustment applied to encoded audio":
        "Regolazione volume applicata all'audio codificato",
    "Target integrated loudness (e.g. -16 streaming, -23 broadcast)":
        "Loudness integrata target (es. -16 streaming, -23 broadcast)",
    "Target true peak": "True peak target",
    "Target loudness range": "Loudness range target",
    "Audio tracks: tick to include, then choose codec, bitrate, channels and sampling rate":
        "Tracce audio: spunta per includere, poi scegli codec, bitrate, canali e campionamento",
    "Subtitle tracks: tick to include, or tick \"Burn\" to hardcode a text subtitle into the video":
        "Tracce sottotitoli: spunta per includere o \"Incorpora\" per masterizzare un sottotitolo testuale nel video",
    "Select the audio and subtitle tracks to keep. For each audio track you can choose the codec, bitrate, channels and sampling rate plus its language tag; copy leaves the stream untouched. The detected language is prefilled and can be overridden.":
        "Seleziona le tracce audio e sottotitoli da mantenere. Per ogni traccia audio puoi scegliere codec, bitrate, canali e campionamento oltre al tag lingua; copy lascia lo stream intatto. La lingua rilevata è precompilata e può essere modificata.",
    "Include this audio track": "Includi questa traccia audio",
    "Include this subtitle track": "Includi questa traccia sottotitoli",
    "Includi traccia audio": "Includi traccia audio",
    "Includi sottotitolo": "Includi sottotitolo",
    "Includi traccia mux": "Includi traccia mux",
    "Incorpora il sottotitolo nel video": "Incorpora il sottotitolo nel video",
    "Masterizza sottotitolo": "Masterizza sottotitolo",
    "Output channel count (original or downmix)":
        "Numero canali output (originale o downmix)",
    "Output sampling rate in Hz": "Frequenza di campionamento output in Hz",
    "Frequenza di campionamento in Hz": "Frequenza di campionamento in Hz",
    "Bitrate for this audio track in kbit/s":
        "Bitrate per questa traccia audio in kbit/s",
    "Bitrate audio in kbit/s": "Bitrate audio in kbit/s",
    "Codec di codifica per questa traccia":
        "Codec di codifica per questa traccia",
    "Encoding for this audio track": "Codifica per questa traccia audio",
    "FFmpeg or an external audio encoder":
        "Encoder audio FFmpeg o esterno",
    "Optional external encoder arguments, for example --quality 5":
        "Argomenti opzionali encoder esterno, ad esempio --quality 5",
    "Track language (ISO 639-2 code, e.g. ita, eng)":
        "Lingua traccia (codice ISO 639-2, es. ita, eng)",
    "Lingua traccia": "Lingua traccia",
    "Track language (ISO 639-2 code)": "Lingua traccia (codice ISO 639-2)",
    "Mark the track as the default track":
        "Segna la traccia come predefinita",
    "Mark the track as forced": "Segna la traccia come forzata",
    "Track delay in milliseconds (positive = later)":
        "Ritardo traccia in millisecondi (positivo = più tardi)",
    "Ritardo traccia": "Ritardo traccia",
    "Ritardo in millisecondi": "Ritardo in millisecondi",
    "Traccia predefinita": "Traccia predefinita",
    "Traccia forzata": "Traccia forzata",
    "Abilita o escludi questa traccia audio":
        "Abilita o escludi questa traccia audio",
    "Remove the selected tracks": "Rimuovi le tracce selezionate",
    "Mux separate video, audio and subtitle files into one MKV. Set language, forced/default flag and delay (ms) per track. Streams are copied, not re-encoded.":
        "Muxa file video, audio e sottotitoli separati in un unico MKV. Imposta lingua, flag forzato/default e ritardo (ms) per traccia. Gli stream vengono copiati, non ricodificati.",
    "The mkvmerge / ffmpeg command used to mux the selected tracks":
        "Il comando mkvmerge / ffmpeg usato per muxare le tracce selezionate",
    "Output MKV file path": "Percorso file MKV output",
    "ISO image or folder containing BDMV": "Immagine ISO o cartella contenente BDMV",
    "Blu-ray sources use FFmpeg's libbluray protocol. Choose an ISO or BDMV folder, then select a playlist/title before analyzing it.":
        "Le sorgenti Blu-ray usano il protocollo libbluray di FFmpeg. Scegli un ISO o cartella BDMV, poi seleziona una playlist/titolo prima di analizzarlo.",
    "Playlist scan details and libbluray diagnostics appear here.":
        "Dettagli scansione playlist e diagnostica libbluray appaiono qui.",
    "Download the latest static FFmpeg build and the optional dovi_tool for Dolby Vision RPU processing. Binaries are stored in applications/ and take priority over the system installation.":
        "Scarica l'ultima build statica di FFmpeg e dovi_tool opzionale per la gestione RPU Dolby Vision. I binari sono salvati in applications/ e hanno priorità sull'installazione di sistema.",
    "Open the FFmpeg tab to install or download missing binaries":
        "Apri la tab FFmpeg per installare o scaricare i binari mancanti",
    "Configure codec-specific options like MeGUI/StaxRip. Empty values keep defaults; unsupported options are disabled for the selected external encoder. The custom row accepts any FFmpeg option.":
        "Configura opzioni specifiche del codec come MeGUI/StaxRip. I valori vuoti mantengono i default; le opzioni non supportate sono disabilitate per l'encoder esterno scelto. La riga personalizzata accetta qualsiasi opzione FFmpeg.",
    "Edit profile.txt directly. One profile per line: Name;ffmpeg video arguments":
        "Modifica direttamente profile.txt. Un profilo per riga: Nome;argomenti video ffmpeg",
    "Optional existing .avs file. Leave empty to generate one from the editor":
        "File .avs esistente opzionale. Lascia vuoto per generarne uno dall'editor",
    "Optional DLL paths, separated by ;": "Percorsi DLL opzionali, separati da ;",
    "Function used by the generated template; its plugin must be installed":
        "Funzione usata dal template generato; il relativo plugin deve essere installato",
    "Avoid duplicate resize/deinterlace processing unless Both is intentional":
        "Evita doppia elaborazione resize/deinterlace salvo scelta intenzionale di Entrambi",
    "AviSynth+ is an executable video source. AutoFFmpeg keeps audio and subtitles from the original file when it generates a script; an external .avs script is used as the complete source.":
        "AviSynth+ è una sorgente video eseguibile. AutoFFmpeg mantiene audio e sottotitoli dal file originale quando genera uno script; uno script .avs esterno viene usato come sorgente completa.",
    "Choose a preset or type a custom filter, for example TemporalDegrain2 or TemporalDegrain2()":
        "Scegli un preset o scrivi un filtro personalizzato, ad esempio TemporalDegrain2 o TemporalDegrain2()",
    "Filter name or AviSynth line": "Nome filtro o riga AviSynth",
    "Use {{INPUT}}, {{SOURCE_FILTER}}, {{PLUGIN_LOADS}} and {{VIDEO_FILTERS}} in a generated script":
        "Usa {{INPUT}}, {{SOURCE_FILTER}}, {{PLUGIN_LOADS}} e {{VIDEO_FILTERS}} in uno script generato",
    "Generated command": "Comando generato",
    "The generated ffmpeg command appears here automatically. You can edit it and run it directly.":
        "Il comando ffmpeg generato appare qui automaticamente. Puoi modificarlo ed eseguirlo direttamente.",
    "The generated ffmpeg command appears here automatically. You can edit it and run it directly.":
        "Il comando ffmpeg generato appare qui automaticamente. Puoi modificarlo ed eseguirlo direttamente.",
    "Choose a preset or type a custom filter, for example TemporalDegrain2 or TemporalDegrain2()":
        "Scegli un preset o scrivi un filtro personalizzato, ad esempio TemporalDegrain2 o TemporalDegrain2()",
    "Generated mux command:": "Comando mux generato:",
    "Download static FFmpeg": "Scarica FFmpeg statico",
    "Muxing...": "Mux in corso...",

    # Wizard strings from assets/i18n catalog
    "Output and filters": "Output e filtri",
    "Choose the destination and optional AviSynth processing.":
        "Scegli la destinazione e l'eventuale elaborazione AviSynth.",
    "Output base name or file name with extension":
        "Nome base o nome file di output con estensione",
    "Output container format": "Formato container di output",
    "Container:": "Container:",
    "Enable AviSynth+": "Abilita AviSynth+",
    "Use the AviSynth+ script/filters from the main window":
        "Usa lo script/filtri AviSynth+ della finestra principale",
    "Video filters:": "Filtri video:",
    "Preflight result and generated command preview":
        "Esito preflight e anteprima comando generato",
    "Review the generated command after finishing. Preflight will stop unsupported codec/container combinations before encoding.":
        "Controlla il comando generato al termine. Il preflight blocca le combinazioni codec/container non supportate prima della codifica.",
    "Preflight failed:": "Preflight fallito:",
    "Ready to encode.": "Pronto per la codifica.",
    "Command preview:": "Anteprima comando:",
    "AutoFFmpeg Quick Encode": "AutoFFmpeg Codifica rapida",
    "Source": "Sorgente",
    "Choose a media file or an AviSynth script.":
        "Scegli un file multimediale o uno script AviSynth.",
    "Input media file or AviSynth script":
        "File multimediale o script AviSynth di input",
    "Choose an input file": "Scegli un file di input",
    "Input:": "Input:",
    "The source will be analyzed before the next step.":
        "La sorgente verrà analizzata prima del passo successivo.",
    "Duration, resolution, codec and HDR information are shown here.":
        "Durata, risoluzione, codec e informazioni HDR sono mostrate qui.",
    "Choose input": "Scegli input",
    "Media (*.mkv *.mp4 *.avi *.mov *.ts *.m2ts *.vob *.avs);;All files (*.*)":
        "Media (*.mkv *.mp4 *.avi *.mov *.ts *.m2ts *.vob *.avs);;Tutti i file (*.*)",
    "Choose an input file before continuing.":
        "Scegli un file di input prima di continuare.",
    "The input file does not exist:": "Il file di input non esiste:",
    "The selected path is a folder, not a media file:":
        "Il percorso selezionato è una cartella, non un file multimediale:",
    "Could not load the source:": "Impossibile caricare la sorgente:",
    "The source could not be analyzed (no probe information).":
        "Impossibile analizzare la sorgente (nessuna informazione di probe).",
    "The source could not be analyzed: no video or audio streams were detected.":
        "Impossibile analizzare la sorgente: nessun flusso video o audio rilevato.",
    "Audio and subtitles": "Audio e sottotitoli",
    "Select the tracks to keep in the output.":
        "Seleziona le tracce da mantenere nell'output.",
    "Scroll to review all audio and subtitle tracks.":
        "Scorri per rivedere tutte le tracce audio e sottotitoli.",
    "Source audio track": "Traccia audio sorgente",
    "Output audio codec": "Codec audio di output",
    "FFmpeg or external audio encoder": "Encoder audio FFmpeg o esterno",
    "Optional external encoder arguments, for example --quality 5":
        "Argomenti opzionali dell'encoder esterno, ad esempio --quality 5",
    "Output channels or downmix": "Canali di output o downmix",
    "Burn this subtitle into the video (text subtitles only)":
        "Incorpora questo sottotitolo nel video (solo sottotitoli testuali)",
    "Select the profile and quality mode.":
        "Seleziona il profilo e la modalità di qualità.",
    "Video encoding profile / preset": "Profilo / preset di codifica video",
    "Video bitrate:": "Bitrate video:",
    "Target size:": "Dimensione target:",
    "Not set": "Non impostata",
    "Desired total file size in MB (0 = not set)":
        "Dimensione totale file desiderata in MB (0 = non impostata)",
    "Apply a ready-made target profile (codec, quality, container, audio).":
        "Applica un profilo target predefinito (codec, qualità, container, audio).",
    "Current settings": "Impostazioni correnti",
    "Profile:": "Profilo:",
    "Device profile: ": "Profilo dispositivo: ",
    "Select a video profile and encoding mode.":
        "Seleziona un profilo video e una modalità di codifica.",
    "Quick wizard": "Procedura guidata",
    "Video:": "Video:",
    "Duration:": "Durata:",
    "Subtitles:": "Sottotitoli:",
    "Color:": "Colore:",
    "Output effettivo:": "Output effettivo:",
    "Output effettivo: (non impostato)": "Output effettivo: (non impostato)",
    "Tema: Scuro": "Tema: Scuro",
    "Tema: Chiaro": "Tema: Chiaro",
    "Tema: Sistema": "Tema: Sistema",
    "Dettagli": "Dettagli",
    "Nascondi dettagli": "Nascondi dettagli",
    "Chiudi": "Chiudi",
    "Codifica fallita": "Encoding failed",
    "dovi_tool not found (optional, for Dolby Vision)":
        "dovi_tool non trovato (opzionale, per Dolby Vision)",
    "detected hardware encoders:": "encoder hardware rilevati:",
    "No hardware encoder detected in this ffmpeg build":
        "Nessun encoder hardware rilevato in questa build di ffmpeg",
}

# Italian-authored source strings -> English translation for English mode.
IT_EN = {
    "Apri": "Open",
    "Aggiungi cartella": "Add folder",
    "File recenti": "Recent files",
    "Esci": "Quit",
    "Ripristina comando": "Reset command",
    "Pulisci log": "Clear log",
    "Cambia tema": "Toggle theme",
    "Segui tema di sistema": "Follow system theme",
    "Opzioni avanzate": "Advanced options",
    "Nascondi opzioni avanzate": "Hide advanced options",
    "Mostra/nascondi comando": "Toggle command panel",
    "Lingua": "Language",
    "Sistema": "System",
    "Procedura guidata": "Quick wizard",
    "Calcola bitrate": "Calculate bitrate",
    "Manuale": "Manual",
    "Informazioni": "About",
    "1 Sorgente": "1 Source",
    "2 Video": "2 Video",
    "3 Tracce": "3 Tracks",
    "4 Output/Coda": "4 Output/Queue",
    "5 Strumenti": "5 Tools",
    "6 Log": "6 Log",
    "Avanzate": "Advanced",
    "Navigazione rapida tra le sezioni": "Quick navigation between sections",
    "Navigazione sezioni": "Section navigation",
    "Seleziona una sezione principale dell'applicazione":
        "Select a main section of the application",
    "Filtri": "Filters",
    "Deband (gradienti)": "Deband (gradients)",
    "Deband": "Deband",
    "Denoise:": "Denoise:",
    "Qualità / analisi": "Quality / analysis",
    "Metrica:": "Metric:",
    "Misura dopo la codifica": "Measure after encoding",
    "Misura qualità output": "Measure output quality",
    "Target VMAF:": "Target VMAF:",
    "Calcola CRF": "Calculate CRF",
    "Calcola CRF adattiva": "Calculate adaptive CRF",
    "CRF adattiva (target VMAF)": "Adaptive CRF (VMAF target)",
    "CRF adattiva": "Adaptive CRF",
    "Loudnorm I:": "Loudnorm I:",
    "Sorgente": "Source",
    "Output effettivo: (non impostato)": "Effective output: (not set)",
    "Apri output": "Open output",
    "Apri FFmpeg / Scarica": "Open FFmpeg / Download",
    "Apri Log": "Open Log",
    "Riprendi job interrotti": "Resume interrupted jobs",
    "Riprende i job interrotti o non completati dalla coda":
        "Resumes interrupted or unfinished jobs from the queue",
    "Ritaglio automatico": "Auto crop",
    "Auto crop": "Auto crop",
    "Denoise:": "Denoise:",
    "Denoise:": "Denoise:",
    "Riduci rumore:": "Denoise:",
    "Ridimensiona / ritaglia": "Resize / crop",
    "Consenti resize / crop": "Resize / crop",
    "Decodifica HW:": "HW decode:",
    "Elabora con:": "Process with:",
    "Fotogrammi:": "Frames:",
    "Taglio:": "Trim:",
    "Guadagno:": "Gain:",
    "Sottotitoli:": "Subs:",
    "Tracce": "Tracks",
    "Coda": "Queue",
    "Profili": "Profiles",
    "Opzioni encoder": "Encoder options",
    "Strumenti - Muxing": "Tools - Muxing",
    "Sorgente AviSynth": "AviSynth source",
    "Sorgente audio": "Audio source",
    "File sorgente": "Source file",
    "Coda dei job": "Job queue",
    "Coda vuota": "Queue empty",
    "Coda job: stato, durata, output. Trascina per riordinare.":
        "Job queue: state, duration, output. Drag to reorder.",
    "Riprova falliti": "Retry failed",
    "Rimuovi completati": "Remove completed",
    "Rimuovi selezionati": "Remove selected",
    "Rimuovi tutte le tracce": "Remove all tracks",
    "Salva coda": "Save queue",
    "Carica coda": "Load queue",
    "Esporta log": "Export log",
    "Filtro log": "Log filter",
    "Cerca nel log...": "Search log...",
    "Filtra le righe visualizzate nel log":
        "Filter the lines displayed in the log",
    "Salva il log corrente in un file": "Save the current log to a file",
    "Binari statici": "Static binaries",
    "Scarica FFmpeg statico": "Download static FFmpeg",
    "Scarica dovi_tool": "Download dovi_tool",
    "Apri cartella applicazioni": "Open applications folder",
    "Annulla download": "Cancel download",
    "Download in corso...": "Download in progress...",
    "Avvio download...": "Starting download...",
    "Annullamento download...": "Cancelling download...",
    "Annulla il download in corso": "Cancel the running download",
    "Annullamento in corso...": "Cancelling...",
    "Analisi cartella fallita": "Folder analysis failed",
    "Analisi fallita": "Analysis failed",
    "Analisi sorgente...": "Analyzing source...",
    "Calcolo bitrate...": "Calculating bitrate...",
    "Avvio codifica...": "Starting encode...",
    "Pronto": "Ready",
    "Nessun file caricato": "No file loaded",
    "Riprendi job interrotti": "Resume interrupted jobs",
    "Riprendere i job interrotti nella coda?":
        "Resume interrupted jobs in the queue?",
    "La coda contiene già dei job. Vuoi aggiungerli o sostituirli?":
        "The queue already contains jobs. Do you want to append or replace them?",
    "Aggiungi": "Append",
    "Sostituisci": "Replace",
    "Annulla": "Cancel",
    "Annullare la codifica in corso?": "Cancel the running encode?",
    "Una codifica è in corso. Uscire e annullarla?":
        "An encode is running. Quit and cancel it?",
    "Spegnere il computer al termine?": "Shut down the computer when done?",
    "Spegnimento tra 60 secondi. Premi Annulla per annullare.":
        "Shutting down in 60 seconds. Press Cancel to abort.",
    "Scarica i binari statici o installa FFmpeg nel sistema.":
        "Download static binaries or install FFmpeg on the system.",
    "Rilascia qui i file o le cartelle": "Drop files or folders here",
    "Trascina qui un file o una cartella": "Drop a file or folder here",
    "Sfoglia...": "Browse...",
    "Riproduci": "Play",
    "Anteprima": "Preview",
    "Anteprime": "Shots",
    "Codifica": "Encode",
    "Annulla": "Cancel",
    "Aggiungi alla coda": "Add to Queue",
    "Avvia coda": "Start Queue",
    "Comando generato": "Generated command",
    "Nascondi comando": "Hide command",
    "Mostra comando": "Show command",
    "Anteprima comando": "Preview command",
    "Esegui comando modificato": "Run edited command",
    "File sorgente": "Source File",
    "Nome output:": "Output name:",
    "Elabora con:": "Process with:",
    "Encoder video:": "Video encoder:",
    "Modalità:": "Mode:",
    "Accel. HW:": "HW accel:",
    "Qualità:": "Quality:",
    "Calcola": "Calculate",
    "Consenti ridimensiona / ritaglia": "Allow resize / crop",
    "Dimensioni:": "Size:",
    "Dim. %:": "Size %:",
    "Ritaglio:": "Crop:",
    "HDR / Colore": "HDR / Color",
    "File HDR10+:": "HDR10+ file:",
    "Denoise:": "Denoise:",
    "Denoise:": "Denoise:",
    "Riduci rumore:": "Denoise:",
    "Capitoli": "Chapters",
    "Mantieni capitoli": "Keep chapters",
    "Metadati": "Metadata",
    "Mantieni metadati": "Keep metadata",
    "Stream separati": "Separate streams",
    "Esporta stream separati (senza mux)":
        "Export separate streams (no mux)",
    "Mantieni file generati": "Keep generated files",
    "Mantieni i file generati": "Keep generated stream files",
    "Deinterlaccia": "Deinterlace",
    "Deinterlaccia (yadif)": "Deinterlace (yadif)",
    "Tracce audio": "Audio tracks",
    "Tracce sottotitoli": "Subtitle tracks",
    "Includi questa traccia audio": "Include this audio track",
    "Includi questa traccia sottotitoli": "Include this subtitle track",
    "Includi questa traccia": "Include this track",
    "Includi traccia audio": "Include audio track",
    "Includi sottotitolo": "Include subtitle",
    "Includi traccia mux": "Include mux track",
    "Incorpora": "Burn",
    "Incorpora il sottotitolo nel video": "Burn subtitle into video",
    "Masterizza sottotitolo": "Burn subtitle",
    "lingua": "lang",
    "Lingua traccia": "Track language",
    "Codec audio": "Audio codec",
    "Bitrate audio": "Audio bitrate",
    "Canali audio": "Audio channels",
    "Campionamento audio": "Audio sampling",
    "Encoder audio": "Audio encoder",
    "Argomenti encoder audio": "Audio encoder arguments",
    "argomenti extra": "extra args",
    "Istantanea": "Snapshot",
    "Ricarica dal disco": "Reload from disk",
    "Salva e ricarica": "Save & reload",
    "Carica catalogo": "Load catalog",
    "Pulisci override": "Clear overrides",
    "Famiglia profilo:": "Profile family:",
    "Default profilo": "Profile default",
    "Valore predefinito": "Default value",
    "Filtro": "Filter",
    "Inserisci filtro:": "Insert filter:",
    "Inserisci": "Insert",
    "Genera template": "Generate template",
    "Carica script": "Load script",
    "Salva script": "Save script",
    "Valida": "Validate",
    "Sorgente": "Source",
    "Sistema": "System",
    "Lingua": "Language",
    "Ingrandisci": "Zoom in",
    "Riduci": "Zoom out",
    "Adatta": "Fit",
    "Copia": "Copy",
    "Taglia": "Cut",
    "Incolla": "Paste",
    "Seleziona tutto": "Select all",
    "Annulla operazione": "Undo",
    "Ripeti operazione": "Redo",
    "Ripristina": "Reset",
    "Salva": "Save",
    "Apri file": "Open file",
    "Chiudi": "Close",
    "Sì": "Yes",
    "No": "No",
    "OK": "OK",
    "Applica": "Apply",
    "Annulla": "Cancel",
    "Conferma": "Confirm",
    "Errore": "Error",
    "Avviso": "Warning",
    "Informazione": "Information",
    "In corso": "Running",
    "Completato": "Done",
    "Fallito": "Failed",
    "Interrotto": "Interrupted",
    "In attesa": "Pending",
    "Annullato": "Cancelled",
    "&Modifica": "&Edit",
    "&Visualizza": "&View",
    "S&trumenti": "&Tools",
    "&Aiuto": "&Help",
    "&File": "&File",
    "Output effettivo:": "Effective output:",
    "Output effettivo: (non impostato)": "Effective output: (not set)",
    "Output effettivo: (file separati, nessun mux)":
        "Effective output: (separate files, no mux)",
    "Tema: Scuro": "Theme: Dark",
    "Tema: Chiaro": "Theme: Light",
    "Tema: Sistema": "Theme: System",
    "Dettagli": "Details",
    "Nascondi dettagli": "Hide details",
    "Chiudi": "Close",
    "Codifica fallita": "Encoding failed",
    "Video:": "Video:",
    "Duration:": "Duration:",
    "Subtitles:": "Subtitles:",
    "Color:": "Color:",
    "dovi_tool non trovato (opzionale, per Dolby Vision)":
        "dovi_tool not found (optional, for Dolby Vision)",
    "encoder hardware rilevati:": "detected hardware encoders:",
    "Nessun encoder hardware rilevato in questa build di ffmpeg":
        "No hardware encoder detected in this ffmpeg build",
}

# Reverse map built from EN_IT; later entries win but values are unique enough.
IT_FROM_EN = dict(EN_IT)
EN_FROM_IT = {it: en for en, it in EN_IT.items()}
EN_FROM_IT.update(IT_EN)


def effective_language(pref=""):
    """Resolve a stored preference (``system``/``en``/``it``) to a language."""
    value = str(pref or "").strip().lower()
    if value == "system":
        value = ""
    if value in SUPPORTED_LANGUAGES:
        return value
    if value in ("", "c", "posix"):
        try:
            locale = QLocale.system().name().split("_")[0].lower()
        except Exception:
            locale = "en"
        return "it" if locale == "it" else "en"
    return "it" if value.startswith("it") else "en"


def translate_text(text, lang):
    """Translate a display string to ``lang`` (``en`` or ``it``)."""
    if not isinstance(text, str) or not text:
        return text
    lang = "it" if str(lang).lower().startswith("it") else "en"
    if lang == "it":
        if text in IT_FROM_EN:
            return IT_FROM_EN[text]
        if text in IT_EN:
            return text
        return text
    if text in EN_FROM_IT:
        return EN_FROM_IT[text]
    return text


def translate_label(text, lang):
    """Translate a dynamic label prefix or sentence, preserving placeholders.

    Dynamic strings often have the form ``"Label: value"``.  If the whole text
    is not in the catalog, the longest matching catalog prefix up to ``": "``
    is translated while keeping the value untouched.
    """
    if not isinstance(text, str) or not text:
        return text
    result = translate_text(text, lang)
    if result != text:
        return result
    if ": " in text:
        prefix, rest = text.split(": ", 1)
        key = prefix + ":"
        translated = translate_text(key, lang)
        if translated != key:
            return translated + " " + rest
        translated = translate_text(prefix, lang)
        if translated != prefix:
            return translated + ": " + rest
    return text
