# Glass Center para One UI

Módulo LSPosed experimental para o Galaxy S23 SM-S911B com One UI 9. O pacote `dev.codex.glasscenter` reúne cinco módulos da coleta de 05/12/2026 em um único APK. O iOS Notifications dessa coleta é o 0.14-header2. O Control Center avulso fica fora desta versão.

## Instalação e volta aos módulos anteriores

1. Registre as configurações e os escopos atuais. Mantenha os aplicativos antigos instalados para preservar os dados.
2. Instale o APK de teste como aplicativo Android e abra o LSPosed. Desative os cinco módulos separados, inclusive outras cópias que ainda estejam ativas. Dois módulos modificando a mesma animação podem interferir entre si.
3. Ative Glass Center em **Interface do sistema** (`com.android.systemui`) e **One UI Home** (`com.sec.android.app.launcher`). Marque `com.samsung.android.biometrics.app.setting` somente se quiser usar o ícone de digital do OneGlass. Evite selecionar outros processos.
4. Abra o Glass Center e toque no nome de cada módulo para ajustar. Os dados privados dos cinco pacotes antigos continuam separados. Os ajustes começam nos padrões desta compilação. As chaves individuais dependem do acesso a preferências compartilhadas do LSPosed. Se ficarem indisponíveis, reabra o aplicativo depois de ativar o módulo e reiniciar.
5. Reinicie o telefone para carregar os novos hooks. É preciso reiniciar os processos de destino depois de mudar as chaves gerais. Os parâmetros de vidro podem ser ajustados com o painel em uso.

Se aparecerem falhas, desative o Glass Center no LSPosed, restaure os escopos anteriores e reinicie. Antes de testar hooks no SystemUI, tenha um caminho de recuperação para desativar módulos caso a interface deixe de responder. O APK usa certificado temporário de teste. Uma compilação futura com outra chave exigirá desinstalar a versão de teste, o que pode apagar as configurações dela.

## O que roda em cada processo

| Recurso | Onde roda | Integração |
| --- | --- | --- |
| i Launcher por Alireza | Home e SystemUI | Mantém atalhos de configuração, gestos, recentes, ícones da barra e callbacks de recursos do Xposed |
| Fluid Motion | Home e SystemUI | Uma implementação de desbloqueio, com tempos e curvas configuráveis. A aba Unlock do launcher conserva as chaves de zoom e entrada. Deixe as duas ativas para controlar os efeitos pelo Fluid Motion |
| OneGlass 8.93 | Home e SystemUI, biometria opcional | Efeitos de ícones, papel de parede e tela de bloqueio |
| iOS Notifications | Home e SystemUI | Perfis, menus e animações. Controla a curva de desfoque quando ativo |
| Liquid Glass 2.8 | SystemUI | Ajustes rápidos e, com iOS Notifications ativo, opção de vidro nos cartões da central desbloqueada |

O processo do SystemUI permanece separado da Home. Cada processo tem a própria memória. A unificação elimina a cópia embutida do Fluid Motion, seis definições repetidas de ícones e a tela antiga de ajustes do Liquid Glass com suas dependências. As quatro outras telas de ajustes continuam disponíveis. Os ajustes do vidro usam um provedor de leitura com verificação do chamador. Não é preciso conceder WRITE_SECURE_SETTINGS. SET_WALLPAPER foi mantida para o OneGlass.

Aparência, Fluid Motion e os controles de vidro utilizam a mesma fila de leitura dentro de cada processo. O trabalhador é liberado após dez segundos sem tarefas. As URLs dos provedores, eventos internos e arquivos de preferências que poderiam colidir foram separados. Os provedores originais que têm formatos distintos continuam usando esses formatos.

O desenho dos cartões reutiliza o callback de notificações, a captura e o renderizador de vidro. Ajustes rápidos e cartões na mesma janela podem reutilizar o mesmo resultado durante uma passagem de desenho. A referência é liberada ao sair dessa passagem. Uma falha de captura ou de shader deixa o fundo original disponível. Os cartões liberam o estado de renderização ao sair da janela. O sensor de gravidade para os reflexos acompanha a abertura do painel. O cache de captura expira após dois segundos de inatividade. Os parâmetros de vidro alteram a amostragem do fundo independentemente da taxa de atualização da tela.

## Validação e memória

Os cinco APKs de entrada somam 15.843.862 bytes em disco e têm 19 arquivos DEX. A compilação testada tem 6.249.696 bytes e dois arquivos DEX. O código DEX descompactado passou de 13.874.652 para 3.941.120 bytes. Esses números não medem a RAM nem a estabilidade da interface.

A validação local cobre a montagem, os componentes do manifesto, 388 IDs de recursos, resolução das referências internas verificadas, reprocessamento dos DEX com D8, CRC, alinhamento e assinaturas v2 e v3. Os testes de lógica usam componentes Android e Xposed simulados. Não há resultado de ART, GPU da Samsung ou LSPosed em aparelho físico nesta versão.

Para testar no S23, execute a mesma sequência antes e depois com [medir.sh](../medir.sh). Com o script em Download, use o Termux com root e troque o nome da saída na segunda rodada.

```sh
su -c 'sh /sdcard/Download/medir.sh' > /sdcard/Download/antes.csv
su -c 'sh /sdcard/Download/medir.sh' > /sdcard/Download/depois.csv
```

Execute a primeira linha com os módulos antigos e a segunda depois de ativar o unificado e reiniciar. Use os mesmos aplicativos, papel de parede, notificações e perfis. Compare PSS no início e no repouso de cada processo separadamente, repetindo a sequência três vezes. Observe se o PSS em repouso continua subindo. Graphics, EGL e bitmaps podem se sobrepor. Uma comparação adicional com o vidro nos cartões desativado ajuda a separar o custo visual da economia da unificação.

Teste expansão de grupos, arrastar e cancelar, deslizar para descartar, ajustes rápidos, tela bloqueada, desbloqueio em um app e na Home, pastas, limpar recentes e carregamento das fontes. Verifique se o painel não fica vazio ao reabrir. Os hooks dependem dos nomes internos da versão da One UI instalada.

## Reproduzir

Use os cinco APKs originais listados em [apk_sha256.txt](../../apk_sha256.txt). A pasta de entrada contém uma subpasta por pacote com o arquivo base.apk. Os APKs, dados de aparelho, fontes e chaves privadas ficam fora deste repositório.

Use as [ferramentas do pacote de correções](../README.md) e adicione a API Xposed 82 com o nome xposed-api-82.jar à pasta de ferramentas. O script requer Python 3, Java 21 e os demais arquivos JAR descritos no diretório pai. Execute nesta pasta.

```sh
python3 ../tests/run.py "$TOOLS/ecj.jar"
python3 tests/run.py "$TOOLS/ecj.jar"
python3 assemble.py --apks "$APKS" --tools "$TOOLS" --out ./Glass-Center-S23-test1.apk
```

Os stubs servem apenas para compilação. Para atualizações com a mesma identidade, passe `--keystore /caminho/privado.p12 --alias seu-alias` e defina STOREPASS no ambiente com a senha do keystore e da chave. Use uma saída nova. A assinatura temporária padrão muda a cada compilação e, portanto, o hash do APK muda também.
