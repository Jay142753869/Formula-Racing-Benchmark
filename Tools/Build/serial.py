"""Local Windows sample-build helper. See Docs/Neon_Handoff.md for tested stages.
Outputs to Builds/_work. Each invocation runs just one stage, not a benchmark.
"""
import os,sys,subprocess as sp,time,ctypes,psutil
from pathlib import Path
root=Path(__file__).resolve().parents[2]
os.chdir(root)
ue=Path(r'D:\DevTools\Epic Games\UE_5.6\Engine')
unity=Path(r'D:\Unity\Hub\Editor\6000.0.85f2\Editor\Unity.exe')
work=root/'Builds'/'_work'
work.mkdir(exist_ok=True,parents=True)
up=root/'Unreal-Engine/FormulaBenchmark.uproject'
phase=sys.argv[1]
target=sys.argv[2] if len(sys.argv)>2 else 'URP'
kind=phase+target if phase in ('setup','build','shot') else phase
log=work/(kind+'.log')
env=os.environ.copy()
ue_shader_phase=phase in ('ueinit','uepack')
env.update(DOTNET_PROCESSOR_COUNT='2',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',UNITY_SHADER_COMPILER_LIMIT='1',NUMBER_OF_PROCESSORS='3' if ue_shader_phase else '2',OMP_NUM_THREADS='1')
dotnet=ue/'Binaries/ThirdParty/DotNet/8.0.300/win-x64/dotnet.exe'
ubt=ue/'Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll'
common=['-MaxParallelActions=1','-NoUBA','-NoHotReload','-NoXGE','-NoSNDBS','-NoFASTBuild']
unrealargs=['-unattended','-nop4','-nosplash','-nosound','-stdout','-FullStdOutLogOutput','-NoAssetRegistryCacheWrite','-corelimit=3','-NoLiveCoding']
if phase in ('ueeditor','uegame'):
 extra=['-NoDebugInfo','-NoLinkerDebugInfo'] if phase=='uegame' else []
 cmd=[dotnet,ubt,'FormulaBenchmarkEditor' if phase=='ueeditor' else 'FormulaBenchmark','Win64','Development' if phase=='ueeditor' else 'Shipping','-Project='+str(up),*common,*extra]
elif phase=='ueinit':
 cmd=[ue/'Binaries/Win64/UnrealEditor-Cmd.exe',up,'-run=pythonscript','-script='+str(up.parent/'Content/Python/setup_ue5_project.py'),'-NullRHI',*unrealargs,*sys.argv[2:]]
elif phase=='uepack':
 cmd=[ue/'Build/BatchFiles/RunUAT.bat','BuildCookRun',f'-project={up}','-NoP4','-platform=Win64','-clientconfig=Shipping','-cook','-map=FormulaCircuit','-skipbuildeditor','-stage','-pak','-archive',f'-archivedirectory={root}/Builds/UE5','-utf8output','-unattended','-additionalcookeroptions=-corelimit=3','-NoCompile','-noP4',*sys.argv[2:]]
elif phase in ('setup','build'):
 method='SetupProject' if phase=='setup' else 'BuildWindowsRelease'
 cmd=[unity,'-batchmode','-quit','-projectPath',root/('Unity-'+target),'-executeMethod',f'FormulaBenchmark.{target}.Editor.ProjectBootstrap.{method}','-buildOutputDir',root/('Builds/Unity-'+target),'-job-worker-count','2','-force-d3d11','-logFile',log,*sys.argv[3:]]
elif phase=='shot':
 folder=root/'Builds'/('Unity-'+target)
 cmd=[folder/('FormulaBenchmark_'+target+'.exe'),'-screen-fullscreen','0','-logFile',log,'-job-worker-count','2','--scenario','showcase','--weather','sunny_noon','--camera','tcam','--cars','1','--quality','balanced','--width','1280','--height','800','--capture-shots','1','--output-dir',work/('Shots'+target),*sys.argv[3:]]
else: raise ValueError(phase)
def memory():
 a=(ctypes.c_ulonglong*8)()
 a[0]=64
 ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(a))
 return a[2]/2**20,a[4]/2**20
lock=ctypes.windll.kernel32.CreateMutexW(None,True,'Local\\FormulaSerialSampleBuild')
if ctypes.windll.kernel32.GetLastError()==183:sys.exit('another build is active')
free,commit=memory()
print(kind,round(free),round(commit),flush=True)
if free<1850 or commit<4000:sys.exit('insufficient headroom before launch')
f=(work/(kind+'.out') if phase in ('setup','build','shot') else log).open('wb')
p=sp.Popen([str(x) for x in cmd],env=env,stdout=f,stderr=sp.STDOUT,creationflags=sp.BELOW_NORMAL_PRIORITY_CLASS|sp.CREATE_NO_WINDOW)
print('PID',p.pid,flush=True)
low=0
with (work/(kind+'.memory')).open('w') as m:
 while p.poll() is None:
  free,commit=memory()
  print(time.strftime('%H:%M:%S'),round(free),round(commit),file=m,flush=True)
  soft_free=280 if phase in ('uegame','uepack') else 700
  hard_free=160 if phase in ('uegame','uepack') else 450
  low=low+1 if free<soft_free or commit<2048 else 0
  if low>=8 or free<hard_free or commit<1024:
   print('low memory guard',free,commit,flush=True)
   try:
    proc=psutil.Process(p.pid)
    children=proc.children(recursive=True)
    proc.terminate()
    for c in reversed(children):
     try:c.terminate()
     except psutil.Error:pass
   except psutil.Error: pass
   sys.exit(98)
  time.sleep(1)
f.close()
print('exit',p.returncode)
sys.exit(p.returncode)
