#include "ctrl.h"

ctrl_action_t ctrl_classify(uint8_t b)
{
    switch (b) {
    case CTRL_ENQ: return CTRL_SEND_ACK;
    case CTRL_BEL: return CTRL_IRQ_ON;
    case CTRL_DC1: return CTRL_IRQ_OFF;
    default:       return CTRL_PASS;
    }
}
