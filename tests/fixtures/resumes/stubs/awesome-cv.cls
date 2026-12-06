% Minimal stand-in for the Awesome-CV class so the synthetic fixture compiles in tests (synthetic, not the real class).
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{awesome-cv}[2026/01/01 test stub]
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax
\LoadClass{article}
\RequirePackage[margin=0.7in]{geometry}
\RequirePackage{enumitem}
\pagestyle{empty}
\newcommand{\name}[2]{\gdef\cv@name{#1 #2}}
\newcommand{\position}[1]{\gdef\cv@position{#1}}
\newcommand{\address}[1]{\gdef\cv@address{#1}}
\newcommand{\mobile}[1]{\gdef\cv@mobile{#1}}
\newcommand{\email}[1]{\gdef\cv@email{#1}}
\AtBeginDocument{\begin{center}{\Large\textbf{\cv@name}}\\ \cv@position\ \cv@address\ \cv@mobile\ \cv@email\end{center}}
\newcommand{\cventry}[5]{\par\noindent\textbf{#1}, #2, #3 \hfill #4\par #5\par}
\newenvironment{cvitems}{\begin{itemize}[leftmargin=12pt,nosep]}{\end{itemize}}
\newenvironment{cvskills}{\begin{tabular}{@{}ll}}{\end{tabular}}
\newcommand{\cvskill}[2]{\textbf{#1} & #2 \\}
\endinput
