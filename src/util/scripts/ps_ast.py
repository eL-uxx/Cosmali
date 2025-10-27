import asyncio
import json
import tempfile
from typing import Any, Dict


async def analyze_powershell_ast(script_content: str) -> Dict[str, Any]:
    powershell_analyzer = r"""
param(
    [string]$ScriptContent,
    [string]$ScriptFile
)
try {
    if (-not $ScriptContent -and $ScriptFile) {
        if (Test-Path -LiteralPath $ScriptFile) {
            $ScriptContent = Get-Content -LiteralPath $ScriptFile -Raw -ErrorAction Stop
        }
    }
    Add-Type -AssemblyName System.Management.Automation -ErrorAction SilentlyContinue
    $errors = $null; $tokens = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($ScriptContent, [ref]$tokens, [ref]$errors)
    $result = @{
        syntax_valid = $errors.Count -eq 0
        syntax_errors = @()
        ast_info = @{
            ast_type = if ($ast) { $ast.GetType().Name } else { 'Unknown' }
            extent = if ($ast) { @{ start_line = $ast.Extent.StartLineNumber; end_line = $ast.Extent.EndLineNumber; text_length = $ast.Extent.Text.Length } } else { @{} }
            token_count = $tokens.Count
            has_param_block   = $false
            has_begin_block   = $false
            has_process_block = $false
            has_end_block     = $false
        }
        command_count = 0
        function_count = 0
        variables = @()
        has_invoke_expression = $false
        has_download_commands = $false
        complexity_score = 0
        parse_errors = @()
    }
    foreach($e in $errors){
        $result.syntax_errors += "${e.ErrorId}: ${e.Message} (Line ${e.Extent.StartLineNumber}, Column ${e.Extent.StartColumnNumber})"
    }
    if ($ast) {
        if ($ast.ScriptBlock -and $ast.ScriptBlock.ParamBlock) { $result.ast_info.has_param_block = $true }
        if ($ast.ScriptBlock -and $ast.ScriptBlock.BeginBlock) { $result.ast_info.has_begin_block = $true }
        if ($ast.ScriptBlock -and $ast.ScriptBlock.ProcessBlock) { $result.ast_info.has_process_block = $true }
        if ($ast.ScriptBlock -and $ast.ScriptBlock.EndBlock) { $result.ast_info.has_end_block = $true }

        $cmds = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.CommandAst] }, $true); $result.command_count = $cmds.Count
        $fns  = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst] }, $true); $result.function_count = $fns.Count
        $vars = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.VariableExpressionAst] }, $true);
            $auto = @(
                'PSVersionTable','PSScriptRoot','PSCommandPath','MyInvocation','ExecutionContext',
                'Error','?','_','Matches','Args','PSItem','PSModuleAutoLoadingPreference'
            )
                $result.variables = @(
                    $vars |
                        ForEach-Object { $_.VariablePath.UserPath } |
                        Where-Object { $_ -and ($_ -notin $auto) -and ($_ -notmatch '^[0-9]+$') } |
                        Sort-Object -Unique
                )
        foreach ($c in $cmds) {
            $n = $c.GetCommandName()
            if ($n -eq 'Invoke-Expression' -or $n -eq 'iex') { $result.has_invoke_expression = $true }
            if ($n -like '*Download*' -or $n -in 'wget','curl','Invoke-WebRequest','iwr') { $result.has_download_commands = $true }
        }
        $ifs   = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.IfStatementAst] }, $true)
        $loops = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.LoopStatementAst] }, $true)
        $trys  = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.TryStatementAst] }, $true)
        $pipes = $ast.FindAll({ $args[0] -is [System.Management.Automation.Language.PipelineAst] }, $true)
        $result.complexity_score = ($ifs.Count*2) + ($loops.Count*3) + ($trys.Count*2) + $result.function_count + ($pipes.Count)
    }
    $result | ConvertTo-Json -Depth 8 -Compress
}
catch {
    @{ syntax_valid = $false; syntax_errors = @("PowerShell AST parser exception: $($_.Exception.Message)"); ast_info = @{ error = $_.Exception.Message; exception_type = $_.Exception.GetType().FullName }; command_count = 0; function_count = 0; variables = @(); has_invoke_expression = $false; has_download_commands = $false; complexity_score = 0; parse_errors = @() } | ConvertTo-Json -Depth 5 -Compress
}
"""

    analyzer_script_path = None
    content_file_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".ps1", delete=False, encoding="utf-8"
        ) as analyzer_file:
            analyzer_file.write(powershell_analyzer)
            analyzer_script_path = analyzer_file.name

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".ps1", delete=False, encoding="utf-8"
        ) as content_file:
            content_file.write(script_content)
            content_file_path = content_file.name

        for exe in ("powershell.exe", "pwsh"):
            try:
                proc = await asyncio.create_subprocess_exec(
                    exe,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    analyzer_script_path,
                    "-ScriptFile",
                    content_file_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    stdout, stderr = await asyncio.wait_for(
                        proc.communicate(), timeout=20
                    )
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.communicate()
                    break
                if proc.returncode == 0 and stdout:
                    try:
                        result = json.loads(stdout.decode("utf-8", errors="replace"))
                        if isinstance(result.get("variables"), str):
                            result["variables"] = [result["variables"]]
                        return result
                    except json.JSONDecodeError:
                        pass
            except FileNotFoundError:
                continue
        return {
            "syntax_valid": False,
            "syntax_errors": ["Analysis error"],
            "ast_info": {},
            "command_count": 0,
            "function_count": 0,
            "variables": [],
            "has_invoke_expression": False,
            "has_download_commands": False,
            "complexity_score": 0,
            "parse_errors": [],
        }
    finally:
        for path in (analyzer_script_path, content_file_path):
            if path:
                try:
                    import os

                    if os.path.exists(path):
                        os.unlink(path)
                except Exception:
                    pass
