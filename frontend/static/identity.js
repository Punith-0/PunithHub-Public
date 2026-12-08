/* Decorative, code-native identities; no external assets or tracking. */
window.ProjectIdentity={
  labels:{skillswap:'SWAP',terralens:'TERRA',callscope:'CALL',signallab:'SIGNAL'},
  subtitles:{skillswap:'CAMPUS SKILL EXCHANGE',terralens:'ECO IMAGE ANALYZER',callscope:'CALL TRANSCRIPT ANALYZER',signallab:'TRAFFIC LEARNING LAB'},
  logo(slug){
    const symbols={
      skillswap:'<path d=\"M28 44H91L76 29M92 76H29L44 91\"/><circle cx=\"35\" cy=\"76\" r=\"5\"/><circle cx=\"85\" cy=\"44\" r=\"5\"/>',
      terralens:'<circle class="planet" cx="60" cy="60" r="31"/><path class="leaf" d="M44 77C33 48 57 39 79 40C81 64 67 80 44 77Z"/><path d="M43 79L70 50M54 67V55M55 66H67"/><path class="scanner" d="M60 10A50 50 0 0 1 110 60"/>',
      callscope:'<path d="M30 34H90V77H61L44 90V77H30Z"/><g class="voice"><path style="--d:0s" d="M43 51V64"/><path style="--d:-.3s" d="M54 43V70"/><path style="--d:-.6s" d="M65 48V66"/><path style="--d:-.9s" d="M76 52V62"/></g>',
      signallab:'<path d="M49 25H71Q78 25 78 32V89H42V32Q42 25 49 25ZM60 89V104M46 104H74"/><circle class="lamp lamp-red" cx="60" cy="40" r="6"/><circle class="lamp lamp-amber" cx="60" cy="57" r="6"/><circle class="lamp lamp-green" cx="60" cy="74" r="6"/><path d="M23 43V60H34M97 77V60H86"/>',
      next:'<path d="M60 29V91M29 60H91"/><path d="M39 23L60 11L81 23M97 39L109 60L97 81M81 97L60 109L39 97M23 81L11 60L23 39"/>'
    };
    const key=Object.hasOwn(symbols,slug)?slug:'next';
    return `<svg class="project-emblem emblem-${key}" viewBox="0 0 120 120" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle class="emblem-orbit" cx="60" cy="60" r="51" stroke-dasharray="34 8 3 8"/>${symbols[key]}</svg>`;
  }
};
document.querySelectorAll('[data-emblem]').forEach(node=>node.innerHTML=window.ProjectIdentity.logo(node.dataset.emblem));

