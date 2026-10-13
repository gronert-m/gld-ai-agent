---
name: gld-sharepoint-upload
description: Use when uploading finalized GLD country or survey-year folders to the WBG SharePoint/OneDrive synced Current Contributors area. Guides safe folder replacement so local year folders overwrite matching SharePoint year folders while remote-only years remain untouched.
---

# GLD SharePoint Upload

## Core Rule

Upload through the locally synced SharePoint/OneDrive folder, not through the SharePoint web URL when working from Codex.

The SharePoint web location:

```text
https://worldbankgroup.sharepoint.com/sites/dap/gld/Current%20Contributors/Forms/AllItems.aspx?id=%2Fsites%2Fdap%2Fgld%2FCurrent%20Contributors%2F510859%5FAS
```

corresponds to the local synced root:

```text
C:/Users/`c(username)'/WBG/GLD - Current Contributors/510859_AS
```

## Replacement Rule

Replace only survey-year folders that exist locally and are part of the upload request.

Do not delete or modify remote SharePoint year folders that are not present locally. For example, if SharePoint has `COD_2004_LFS`, `COD_2012_LFS`, and `COD_2025_LFS`, but the local upload contains only `COD_2004_LFS` and `COD_2012_LFS`, replace the contents of `2004` and `2012` only. Leave `COD_2025_LFS` untouched.

## Workflow

1. Identify the local source folder or folders to upload.
2. Identify the destination under the synced SharePoint root.
3. List local survey-year folders and remote survey-year folders.
4. Build the replacement set from local survey-year folders only.
5. For each local survey-year folder, overwrite the matching destination folder contents.
6. Do not run a delete against the parent country folder.
7. After copying, compare local and destination file listings for the uploaded folders.

## Safe Command Pattern

Use a folder-by-folder sync, never a broad delete at the country root.

For each local survey-year folder:

```bash
rsync -av --delete "/local/path/COD_2004_LFS/" "/sharepoint/root/COD/COD_2004_LFS/"
rsync -av --delete "/local/path/COD_2012_LFS/" "/sharepoint/root/COD/COD_2012_LFS/"
```

The trailing slashes matter: they replace the contents of the matching destination folder rather than nesting the source folder inside it.

## Dry Run First

Before running a destructive sync, run:

```bash
rsync -avn --delete "/local/path/COD_2004_LFS/" "/sharepoint/root/COD/COD_2004_LFS/"
```

Review the dry-run output. Because `--delete` removes destination files absent from the local matching folder, request explicit user approval before running the real sync.

## Cases

Single survey-year folder:

```bash
rsync -avn --delete "/local/GLD/COD/COD_2004_LFS/" "/sharepoint/510859_AS/COD/COD_2004_LFS/"
rsync -av  --delete "/local/GLD/COD/COD_2004_LFS/" "/sharepoint/510859_AS/COD/COD_2004_LFS/"
```

Multiple selected survey-year folders:

```bash
rsync -avn --delete "/local/GLD/COD/COD_2004_LFS/" "/sharepoint/510859_AS/COD/COD_2004_LFS/"
rsync -avn --delete "/local/GLD/COD/COD_2012_LFS/" "/sharepoint/510859_AS/COD/COD_2012_LFS/"
```

Then run the same commands without `-n` only after approval.

New local survey-year folder not present on SharePoint:

- Create the destination folder by syncing that local folder.
- This is allowed if the upload request includes the year.

Remote-only survey-year folder:

- Leave untouched.
- Do not delete because it is absent locally.

## Validation

After upload:

- Confirm each uploaded local year folder exists at the SharePoint destination.
- Confirm remote-only year folders still exist.
- Compare file counts or run a non-destructive listing diff for uploaded folders.
- Let OneDrive finish syncing before treating the upload as complete.

## Safety Requirements

- Do not use `rm -rf` on SharePoint-synced folders.
- Do not run `rsync --delete` against the country root unless the user explicitly requests replacing the entire country folder.
- Always run a dry run before a destructive sync.
- Always get explicit approval before the real overwrite.
- Keep the upload scope to the survey-year folders named or present in the local upload set.
